// photokit-bridge — minimal PhotoKit access for PhotoBuddy.
// Reads the system photo library (including hidden assets), renders
// current-version thumbnails, and reports local<->cloud identifiers.
// This binary is the ONLY component that talks to Photos.

import Foundation
import Photos
import ImageIO
import UniformTypeIdentifiers
import AVFoundation

struct JSONOut {
    static func print(_ obj: Any) {
        guard JSONSerialization.isValidJSONObject(obj),
              let data = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys]),
              let s = String(data: data, encoding: .utf8) else {
            FileHandle.standardError.write(Data("failed to encode JSON\n".utf8))
            exit(2)
        }
        Swift.print(s)
    }
}

func iso(_ d: Date?) -> String? {
    guard let d else { return nil }
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return f.string(from: d)
}

func parseDate(_ s: String) -> Date? {
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime]
    if let d = f.date(from: s) { return d }
    let df = DateFormatter()
    df.locale = Locale(identifier: "en_US_POSIX")
    df.dateFormat = "yyyy-MM-dd"
    return df.date(from: s)
}

func requestAuth() -> PHAuthorizationStatus {
    let sem = DispatchSemaphore(value: 0)
    var status: PHAuthorizationStatus = .notDetermined
    PHPhotoLibrary.requestAuthorization(for: .readWrite) { s in
        status = s
        sem.signal()
    }
    sem.wait()
    return status
}

func authName(_ s: PHAuthorizationStatus) -> String {
    switch s {
    case .authorized: return "authorized"
    case .limited: return "limited"
    case .denied: return "denied"
    case .restricted: return "restricted"
    case .notDetermined: return "notDetermined"
    @unknown default: return "unknown"
    }
}

func assetJSON(_ a: PHAsset) -> [String: Any] {
    var d: [String: Any] = [
        "id": a.localIdentifier,
        "uuid": a.localIdentifier.split(separator: "/").first.map(String.init) ?? a.localIdentifier,
        "kind": a.mediaType == .video ? "video" : (a.mediaType == .audio ? "audio" : "photo"),
        "duration": a.duration,
        "width": a.pixelWidth,
        "height": a.pixelHeight,
        "hidden": a.isHidden,
        "favorite": a.isFavorite,
        "screenshot": a.mediaSubtypes.contains(.photoScreenshot),
        "edited": a.hasAdjustments
    ]
    d["date"] = iso(a.creationDate)
    if let loc = a.location { d["lat"] = loc.coordinate.latitude; d["lon"] = loc.coordinate.longitude }
    if let res = PHAssetResource.assetResources(for: a).first {
        if #available(macOS 27, *) { d["filename"] = res.filename }
        else { d["filename"] = res.originalFilename }
    }
    return d
}

func fetchOptions(since: Date?, until: Date?) -> PHFetchOptions {
    let opts = PHFetchOptions()
    opts.includeHiddenAssets = true
    opts.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: true)]
    var preds: [NSPredicate] = []
    if let since { preds.append(NSPredicate(format: "creationDate >= %@", since as NSDate)) }
    if let until { preds.append(NSPredicate(format: "creationDate < %@", until as NSDate)) }
    if !preds.isEmpty { opts.predicate = NSCompoundPredicate(andPredicateWithSubpredicates: preds) }
    return opts
}

func enumerate(hidden: Bool?, since: Date?, until: Date?) {
    let result = PHAsset.fetchAssets(with: fetchOptions(since: since, until: until))
    var out: [[String: Any]] = []
    out.reserveCapacity(result.count)
    result.enumerateObjects { a, _, _ in
        if let hidden, a.isHidden != hidden { return }
        out.append(assetJSON(a))
    }
    JSONOut.print(out)
}

func findAsset(_ id: String) -> PHAsset? {
    // Accept a full local identifier or a bare UUID.
    var candidates = [id]
    if !id.contains("/") { candidates = ["\(id)/L0/001", id] }
    for c in candidates {
        let r = PHAsset.fetchAssets(withLocalIdentifiers: [c], options: nil)
        if r.count > 0 { return r.firstObject }
    }
    return nil
}

@discardableResult
func writeJPEG(_ cg: CGImage, to path: String) -> Bool {
    let url = URL(fileURLWithPath: path)
    try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    guard let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.jpeg.identifier as CFString, 1, nil) else {
        FileHandle.standardError.write(Data("cannot create output: \(path)\n".utf8))
        return false
    }
    CGImageDestinationAddImage(dest, cg, [kCGImageDestinationLossyCompressionQuality: 0.86] as CFDictionary)
    if !CGImageDestinationFinalize(dest) {
        FileHandle.standardError.write(Data("failed to write: \(path)\n".utf8))
        return false
    }
    return true
}

func downsampledJPEG(_ data: Data, maxSize: Int, to path: String) -> (Int, Int)? {
    guard let src = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
    let opts: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceThumbnailMaxPixelSize: maxSize,
        kCGImageSourceCreateThumbnailWithTransform: true
    ]
    guard let cg = CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary) else { return nil }
    guard writeJPEG(cg, to: path) else { return nil }
    return (cg.width, cg.height)
}

func videoFrame(_ asset: PHAsset, size: Int) -> CGImage? {
    let sem = DispatchSemaphore(value: 0)
    var av: AVAsset?
    let opts = PHVideoRequestOptions()
    opts.isNetworkAccessAllowed = true
    opts.version = .current
    PHImageManager.default().requestAVAsset(forVideo: asset, options: opts) { a, _, info in
        if let err = info?[PHImageErrorKey] as? Error {
            FileHandle.standardError.write(Data("video error: \(err)\n".utf8))
        }
        av = a
        sem.signal()
    }
    _ = sem.wait(timeout: .now() + 180)
    guard let av else { return nil }
    let gen = AVAssetImageGenerator(asset: av)
    gen.appliesPreferredTrackTransform = true
    gen.maximumSize = CGSize(width: size, height: size)
    let seconds = min(1.0, max(0.0, asset.duration / 3.0))
    return try? gen.copyCGImage(at: CMTime(seconds: seconds, preferredTimescale: 600), actualTime: nil)
}

func renderAsset(_ asset: PHAsset, size: Int, to path: String) -> (Bool, String?, Int, Int, String) {
    if asset.mediaType == .video {
        guard let cg = videoFrame(asset, size: size) else {
            return (false, "no video frame", 0, 0, "video")
        }
        guard writeJPEG(cg, to: path) else { return (false, "write failed", 0, 0, "video") }
        return (true, nil, cg.width, cg.height, "video")
    }
    let opts = PHImageRequestOptions()
    opts.deliveryMode = .highQualityFormat
    opts.isNetworkAccessAllowed = true
    opts.version = .current
    opts.isSynchronous = false
    let sem = DispatchSemaphore(value: 0)
    var data: Data?
    var failure: String?
    PHImageManager.default().requestImageDataAndOrientation(for: asset, options: opts) { d, uti, orientation, info in
        if let err = info?[PHImageErrorKey] as? Error {
            failure = err.localizedDescription
            sem.signal()
            return
        }
        if let degraded = info?[PHImageResultIsDegradedKey] as? Bool, degraded { return }
        data = d
        sem.signal()
    }
    _ = sem.wait(timeout: .now() + 180)
    guard failure == nil, let data, let (w, h) = downsampledJPEG(data, maxSize: size, to: path) else {
        return (false, failure ?? "no image", 0, 0, "photo")
    }
    return (true, nil, w, h, "photo")
}

func render(id: String, size: Int, out path: String) {
    guard let asset = findAsset(id) else {
        FileHandle.standardError.write(Data("asset not found: \(id)\n".utf8))
        exit(3)
    }
    let (ok, err, w, h, kind) = renderAsset(asset, size: size, to: path)
    guard ok else {
        FileHandle.standardError.write(Data("render failed for \(id): \(err ?? "unknown")\n".utf8))
        exit(4)
    }
    JSONOut.print(["ok": true, "id": id, "path": path, "width": w, "height": h, "kind": kind])
}

func renderBatch(ids: [String], outDir: String, size: Int) {
    try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
    var applied = 0
    var errors: [[String: Any]] = []
    for (i, id) in ids.enumerated() {
        guard let asset = findAsset(id) else {
            errors.append(["id": id, "error": "not found"])
            continue
        }
        let uuid = asset.localIdentifier.split(separator: "/").first.map(String.init) ?? id
        let path = (outDir as NSString).appendingPathComponent("\(uuid).jpg")
        let (ok, err, _, _, _) = renderAsset(asset, size: size, to: path)
        if ok { applied += 1 } else { errors.append(["id": id, "error": err ?? "unknown"]) }
        if (i + 1) % 10 == 0 {
            FileHandle.standardError.write(Data("  rendered \(i + 1)/\(ids.count)\n".utf8))
        }
    }
    JSONOut.print([
        "ok": true, "requested": ids.count, "applied": applied,
        "failed": errors.count, "errors": Array(errors.prefix(20))
    ])
}

func readIDs(_ path: String) -> [String] {
    guard let text = try? String(contentsOfFile: path, encoding: .utf8) else { return [] }
    return text.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
}

func mutate(action: String, name: String?, ids: [String]) {
    let result = PHAsset.fetchAssets(withLocalIdentifiers: ids, options: nil)
    var assets: [PHAsset] = []
    result.enumerateObjects { a, _, _ in assets.append(a) }
    guard !assets.isEmpty else {
        JSONOut.print(["ok": false, "error": "no matching assets", "requested": ids.count])
        exit(3)
    }
    var failure: Error?
    let sem = DispatchSemaphore(value: 0)
    PHPhotoLibrary.shared().performChanges({
        switch action {
        case "delete":
            PHAssetChangeRequest.deleteAssets(assets as NSArray)
        case "album":
            let req = PHAssetCollectionChangeRequest.creationRequestForAssetCollection(
                withTitle: name ?? "PhotoBuddy Trash"
            )
            req.addAssets(assets as NSArray)
        default:
            break
        }
    }) { success, err in
        failure = err
        sem.signal()
    }
    sem.wait()
    if let failure {
        JSONOut.print(["ok": false, "error": failure.localizedDescription, "requested": ids.count])
        exit(8)
    }
    JSONOut.print(["ok": true, "action": action, "applied": assets.count, "requested": ids.count])
}

func debugInfo(id: String?) {
    var out: [String: Any] = [
        "readWrite": authName(PHPhotoLibrary.authorizationStatus(for: .readWrite)),
        "addOnly": authName(PHPhotoLibrary.authorizationStatus(for: .addOnly))
    ]
    let opts = fetchOptions(since: nil, until: nil)
    let all = PHAsset.fetchAssets(with: opts)
    var hidden = 0
    all.enumerateObjects { a, _, _ in if a.isHidden { hidden += 1 } }
    out["fetchAll"] = all.count
    out["fetchAllHidden"] = hidden
    out["fetchImages"] = PHAsset.fetchAssets(with: .image, options: opts).count
    out["fetchVideos"] = PHAsset.fetchAssets(with: .video, options: opts).count

    let predOpts = fetchOptions(since: nil, until: nil)
    predOpts.predicate = NSPredicate(format: "isHidden == true")
    out["predicateHidden"] = PHAsset.fetchAssets(with: predOpts).count

    if let id {
        let local = id.contains("/") ? id : "\(id)/L0/001"
        let one = PHAsset.fetchAssets(withLocalIdentifiers: [local], options: nil)
        out["lookup"] = one.count
        out["lookupHidden"] = one.firstObject?.isHidden ?? false
        var suffixes: [String: Int] = [:]
        for s in ["000", "001", "002", "003", "010", "100"] {
            let r = PHAsset.fetchAssets(withLocalIdentifiers: ["\(id)/L0/\(s)"], options: nil)
            suffixes[s] = r.count
        }
        out["suffixes"] = suffixes
    }
    JSONOut.print(out)
}

// MARK: - main

let args = Array(CommandLine.arguments.dropFirst())
guard let cmd = args.first else {
    FileHandle.standardError.write(Data("usage: photokit-bridge count|enumerate|render|render-batch|mutate|auth|debug\n".utf8))
    exit(1)
}

var opts: [String: String] = [:]
var flags = Set<String>()
var i = 1
while i < args.count {
    let a = args[i]
    if a.hasPrefix("--") {
        if a == "--hidden" || a == "--visible" || a == "--all" || a == "--json" {
            flags.insert(a)
        } else if i + 1 < args.count {
            opts[a] = args[i + 1]
            i += 1
        }
    }
    i += 1
}

let status = requestAuth()
if status != .authorized && status != .limited {
    JSONOut.print(["error": "photo library access denied", "status": authName(status)])
    exit(7)
}

let hiddenFilter: Bool? = flags.contains("--hidden") ? true : (flags.contains("--visible") ? false : nil)
let since = opts["--since"].flatMap(parseDate)
let until = opts["--until"].flatMap(parseDate)

switch cmd {
case "auth":
    JSONOut.print(["status": authName(status)])
case "count":
    let r = PHAsset.fetchAssets(with: fetchOptions(since: nil, until: nil))
    var total = 0, hidden = 0
    r.enumerateObjects { a, _, _ in
        total += 1
        if a.isHidden { hidden += 1 }
    }
    JSONOut.print(["total": total, "hidden": hidden, "visible": total - hidden, "status": authName(status)])
case "enumerate":
    enumerate(hidden: hiddenFilter, since: since, until: until)
case "render":
    guard let id = opts["--id"], let out = opts["--out"] else {
        FileHandle.standardError.write(Data("render requires --id and --out\n".utf8))
        exit(1)
    }
    render(id: id, size: Int(opts["--size"] ?? "1024") ?? 1024, out: out)
case "mutate":
    guard let action = opts["--action"], let idsFile = opts["--ids-file"] else {
        FileHandle.standardError.write(Data("mutate requires --action and --ids-file\n".utf8))
        exit(1)
    }
    mutate(action: action, name: opts["--name"], ids: readIDs(idsFile))
case "render-batch":
    guard let idsFile = opts["--ids-file"], let outDir = opts["--out-dir"] else {
        FileHandle.standardError.write(Data("render-batch requires --ids-file and --out-dir\n".utf8))
        exit(1)
    }
    renderBatch(ids: readIDs(idsFile), outDir: outDir, size: Int(opts["--size"] ?? "512") ?? 512)
case "debug":
    debugInfo(id: opts["--id"])
default:
    FileHandle.standardError.write(Data("unknown command: \(cmd)\n".utf8))
    exit(1)
}
