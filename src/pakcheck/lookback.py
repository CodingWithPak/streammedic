"""How far back the event-log checks look and the report shows, said once.

The collectors build their queries from this number and the rules build
their sentences from it, so what the report claims to have checked is
always what was asked.
"""

LOOK_BACK_DAYS = 30

# What the report shows by default: findings from this many days before
# the scan, plus anything true now. Every sentence that says how far
# back "recent" goes is built from this number.
RECENT_DAYS = 7
