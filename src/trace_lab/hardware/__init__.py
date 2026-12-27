"""Hardware-facing adapters for TRACE.

The reasoning engine must not import this package.  Adapters in this package are
observation-only unless a future, separately reviewed execution boundary is
introduced.  In particular, this package contains no NeuraPy or gripper calls.
"""
