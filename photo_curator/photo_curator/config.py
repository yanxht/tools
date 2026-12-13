from pathlib import Path

VERSION = "0.1.0"

DEFAULT_LIBRARY = Path.home() / "Pictures" / "Photos Library.photoslibrary"
DEFAULT_CACHE = Path.home() / "Library" / "Caches" / "photobuddy"
DEFAULT_OUT = Path("report")

# Event segmentation
EVENT_GAP_MINUTES = 20
GPS_SPLIT_KM = 1.0

# Duplicate clustering
CLUSTER_TIME_WINDOW_MINUTES = 10
CLUSTER_SIMILARITY = 0.80       # merge within the time window
CLUSTER_STRONG_SIMILARITY = 0.92  # merge even outside the time window

# Selection
KEEP_PHOTOS = 3
KEEP_VIDEOS = 2
DIVERSITY_LAMBDA = 0.35

# Rendering
THUMB_SIZE = 1024
EXPORT_TIMEOUT_SECONDS = 1800
