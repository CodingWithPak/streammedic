"""The most characters of a name or other text read from Windows.

The collectors' commands cut the names they return to it, and the rules
cut what they show to it and take a name whose full length is longer as
a cut name, which is never a listed one. It is one limit: if the rules
allowed more than a command returns, a cut name could read as whole.
"""

MAX_TEXT_CHARS = 80
