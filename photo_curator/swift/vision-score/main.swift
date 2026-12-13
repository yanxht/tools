// vision-score — local face/quality scoring for PhotoBuddy.
// Input: a manifest of image paths (one per line). Output: JSON array.
// No network, no image output.

import Foundation
import Vision
import CoreImage
import ImageIO

func loadCGImage(_ path: String) -> CGImage? {
    let url = URL(fileURLWithPath: path)
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
    return CGImageSourceCreateImageAtIndex(src, 0, nil)
}

func analyze(_ path: String) -> [String: Any] {
    guard let cg = loadCGImage(path) else {
        return ["path": path, "error": "unreadable"]
    }
    var faces = 0
    var area = 0.0
    var quality = 0.0
    var smile = 0.0
    var eyes = 0.0

    let faceReq = VNDetectFaceRectanglesRequest()
    let qualityReq = VNDetectFaceCaptureQualityRequest()
    do {
        let handler = VNImageRequestHandler(cgImage: cg, options: [:])
        try handler.perform([faceReq, qualityReq])
        let rects = faceReq.results ?? []
        faces = rects.count
        for r in rects {
            let b = r.boundingBox
            area += Double(b.width * b.height)
        }
        let quals = (qualityReq.results ?? []).compactMap { $0.faceCaptureQuality }.map { Double($0) }
        if !quals.isEmpty { quality = quals.reduce(0, +) / Double(quals.count) }
    } catch {
        return ["path": path, "error": error.localizedDescription]
    }

    if faces > 0 {
        let options: [String: Any] = [
            CIDetectorAccuracy: CIDetectorAccuracyHigh,
            CIDetectorSmile: true,
            CIDetectorEyeBlink: true
        ]
        if let detector = CIDetector(ofType: CIDetectorTypeFace, context: nil, options: options) {
            let ci = CIImage(cgImage: cg)
            if let feats = detector.features(in: ci) as? [CIFaceFeature], !feats.isEmpty {
                smile = Double(feats.filter { $0.hasSmile }.count) / Double(feats.count)
                let open = feats.map { f -> Double in
                    let left = f.leftEyeClosed ? 0.0 : 1.0
                    let right = f.rightEyeClosed ? 0.0 : 1.0
                    return (left + right) / 2.0
                }
                eyes = open.reduce(0, +) / Double(open.count)
            } else {
                smile = 0.5
                eyes = 0.5
            }
        }
    }

    return [
        "path": path,
        "faces": faces,
        "face_area": area,
        "face_quality": quality,
        "smile": smile,
        "eyes_open": eyes
    ]
}

let args = Array(CommandLine.arguments.dropFirst())
var manifest: String?
var single: String?
var i = 0
while i < args.count {
    if args[i] == "--manifest", i + 1 < args.count { manifest = args[i + 1]; i += 1 }
    if args[i] == "--path", i + 1 < args.count { single = args[i + 1]; i += 1 }
    i += 1
}

var paths: [String] = []
if let single { paths = [single] }
if let manifest, let text = try? String(contentsOfFile: manifest, encoding: .utf8) {
    paths = text.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
}
if paths.isEmpty {
    FileHandle.standardError.write(Data("usage: vision-score --manifest paths.txt | --path image.jpg\n".utf8))
    exit(1)
}

var out: [[String: Any]] = []
out.reserveCapacity(paths.count)
for p in paths {
    autoreleasepool {
        out.append(analyze(p))
    }
}
guard JSONSerialization.isValidJSONObject(out),
      let data = try? JSONSerialization.data(withJSONObject: out, options: [.sortedKeys]),
      let text = String(data: data, encoding: .utf8) else {
    FileHandle.standardError.write(Data("failed to encode JSON\n".utf8))
    exit(2)
}
print(text)
