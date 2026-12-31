"""Scene-based video splitting library, CLI, and microservice."""

from video_cutter.core.cutter import CutResult, SegmentInfo, cut_video

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "CutResult",
    "SegmentInfo",
    "cut_video",
]
