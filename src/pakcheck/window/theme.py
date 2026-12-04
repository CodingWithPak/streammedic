"""Colours, faces and the style sheet of the window.

The look follows Cutout's: paper, ink, warm greys and one orange used
like a highlighter, an italic serif for titles, thin rules, square
corners and no shadows. Every colour and size the window draws with is
named here. Faces are the ones Windows ships; nothing is bundled.
"""

PAPER = "#FBF8F3"
PAPER_HOVER = "#F2ECE3"
INK = "#1E1A16"
INK_HOVER = "#3A332C"
QUIET = "#4A443C"  # quiet lines: 7:1 or more on the paper
INK_FAINT = "#C4BCB0"  # a control that cannot be used now
RULE = "#DDD4C7"
RULE_SOFT = "#EEE7DC"  # the hairline between rows inside a check
ORANGE = "#E8641E"  # the focus ring and the working mark
ORANGE_INK = "#A9440C"  # orange dark enough for small words
PROBLEM_INK = "#9E2B22"  # the word "Problem" on a bad finding

# The light: flat colours chosen to sit with the paper. The words
# beside it carry the state as well.
LAMP_RED = "#B5362B"
LAMP_AMBER = "#DDA11F"
LAMP_GREEN = "#4E8A4A"

TITLE_FACES = ["Sitka Banner", "Sitka Heading", "Georgia", "serif"]
HEADING_FACES = ["Sitka Heading", "Georgia", "serif"]
BODY_FACES = ["Segoe UI Variable Text", "Segoe UI", "Arial", "sans-serif"]

# Sizes, in pixels.
PAGE_MARGIN = 40
PAGE_TOP = 36  # above the verdict
PAGE_BOTTOM = 28  # under the last check, the only space below the content
CONTENT_MAX_WIDTH = 760
NAME_COLUMN = 150  # the check names down the left
SLOT_WIDTH = NAME_COLUMN  # the light or the mark, above the check names
GUTTER = 24  # between the name column and the rows
INSET = 6  # a row's text sits this far inside its focus ring
ROW_PAD = 11
WINDOW_SIZE = (900, 720)
WINDOW_MIN = (600, 520)


def faces(names):
    """Return a Qt style sheet font-family list."""
    return ", ".join(f'"{name}"' for name in names)


STYLE = f"""
QWidget {{
    color: {INK};
    font-family: {faces(BODY_FACES)};
    font-size: 15px;
}}
QLabel {{
    qproperty-indent: 0;
    background: transparent;
}}
QMainWindow, QWidget#page, QWidget#content, QWidget#footer {{
    background: {PAPER};
}}
QScrollArea {{
    border: none;
    background: {PAPER};
}}
QLabel#sentence {{
    font-family: {faces(TITLE_FACES)};
    font-style: italic;
    font-size: 36px;
}}
QLabel#subline {{
    color: {QUIET};
    font-size: 14px;
}}
QLabel#checkname {{
    font-family: {faces(HEADING_FACES)};
    font-style: italic;
    font-size: 17px;
    color: {QUIET};
}}
QLabel#okline, QLabel#reason, QLabel#note {{
    color: {QUIET};
    font-size: 14px;
}}
QLabel#title {{
    font-size: 16px;
    font-weight: 600;
}}
QLabel#title[level="warn"] {{
    font-weight: 400;
}}
QLabel#found {{
    color: {QUIET};
    font-size: 14px;
}}
QLabel#severity {{
    color: {QUIET};
    font-size: 13px;
}}
QLabel#severity[level="bad"] {{
    color: {PROBLEM_INK};
    font-weight: 600;
}}
QLabel#severity[level="warn"] {{
    color: {ORANGE_INK};
    font-weight: 600;
}}
QLabel#means {{
    font-size: 14px;
}}
QLabel#stephead {{
    color: {QUIET};
    font-size: 13px;
}}
QLabel#stepnumber {{
    font-family: {faces(HEADING_FACES)};
    font-style: italic;
    color: {QUIET};
    font-size: 15px;
}}
QLabel#step {{
    font-size: 14px;
}}
QPushButton {{
    background: transparent;
    border: 1px solid {INK};
    padding: 8px 20px;
    outline: none;
}}
QPushButton:hover {{
    background: {PAPER_HOVER};
}}
QPushButton:focus {{
    border: 2px solid {ORANGE};
    padding: 7px 19px;
}}
QPushButton:disabled {{
    color: {INK_FAINT};
    border-color: {RULE};
}}
QScrollBar:vertical {{
    background: {RULE_SOFT};
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #8C8478;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {INK};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
}}
"""
