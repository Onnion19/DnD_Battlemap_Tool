"""Tool names shared by the session, the view and the tool bar.

Kept free of imports so any module can use it without creating import cycles.
"""

PAN = "pan"
HIDE = "hide"
REVEAL = "reveal"
SELECT = "select"
EDIT = "edit"
ROTATE_CW = "rotate_cw"
ROTATE_CCW = "rotate_ccw"

FOG_TOOLS = (HIDE, REVEAL)
# Built-in tool/rotation command names, which a shape kind may not reuse.
RESERVED_TOOLS = frozenset({PAN, HIDE, REVEAL, SELECT, EDIT, ROTATE_CW, ROTATE_CCW})
