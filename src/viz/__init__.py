"""Visualization — dashboard, snapshot generation, and parameter control."""
from .snapshot import tree_snapshot, compute_metrics
from .params import TuningParams
from .server import router as viz_router, configure as viz_configure
