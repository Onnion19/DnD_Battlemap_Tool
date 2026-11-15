"""Tool names shared by the session, the view and the tool bar.

Kept free of imports so any module can use it without creating import cycles.
"""

PAN = "pan"
HIDE = "hide"
REVEAL = "reveal"
SELECT = "select"
EDIT = "edit"

FOG_TOOLS = (HIDE, REVEAL)
# Built-in tool names, which a shape kind may not reuse as its own tool key.
RESERVED_TOOLS = frozenset({PAN, HIDE, REVEAL, SELECT, EDIT})
