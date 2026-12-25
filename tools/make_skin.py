"""Write the TuneIn interface's skin XML. Its twelve rows of cards differ only in their
ids, and Kodi gives an addon's window no way to repeat a piece of XML.

    python3 tools/make_skin.py

Ids are the ones window.py uses: rows 301-306 and 321-326, each heading its row + 10;
the grid of cards 400; and 410, a grid of flat tiles for things that have no pictures.
"""
from pathlib import Path

OUT = (Path(__file__).resolve().parent.parent / "plugin.audio.tuneinradio" / "resources"
       / "skins" / "Default" / "1080i" / "script-tunein-main.xml")
ROWS = [301, 302, 303, 304, 305, 306, 321, 322, 323, 324, 325, 326]

BACKGROUND, PANEL, RAISED = "FF0B1B2B", "FF12283D", "FF1D3A55"
TEAL, WHITE, GREY = "FF14D8CC", "FFFFFFFF", "FFA9BACB"

SIDEBAR = 300
CARD = 220
PITCH = 248  # from one card to the next
CARD_TOP, CARD_LEFT = 14, 16  # room for the focused card to grow
TOP = 112  # where the rows and the grid start
LEFT = SIDEBAR + 28
WIDTH = 1920 - LEFT
HEADING = 52
ROW = HEADING + CARD_TOP + CARD + 82  # from one row to the next
GRID_ROW = CARD_TOP + CARD + 88
TILE_WIDTH, TILE_HEIGHT, TILE_GAP = 288, 138, 28
BAR = 116


def image(left, top, width, height, texture, colour="", border=0, extra="", diffuse="",
          fallback=""):
    attributes = "".join(' %s="%s"' % pair for pair in (
        ("border", border), ("diffuse", diffuse), ("fallback", fallback)) if pair[1])
    tint = "<colordiffuse>%s</colordiffuse>" % colour if colour else ""
    return ('<control type="image"><left>%s</left><top>%s</top><width>%s</width>'
            '<height>%s</height>%s%s<texture%s>%s</texture></control>'
            % (left, top, width, height, tint, extra, attributes, texture))


def label(left, top, width, height, text, font="font12", colour=WHITE, extra="",
          control_id="", align="left"):
    return ('<control type="label"%s><left>%s</left><top>%s</top><width>%s</width>'
            '<height>%s</height><font>%s</font><textcolor>%s</textcolor><align>%s</align>'
            '<aligny>center</aligny>%s<label>%s</label></control>'
            % (' id="%s"' % control_id if control_id else "", left, top, width, height,
               font, colour, align, extra, text))


def visible(condition):
    return "<visible>%s</visible>" % condition


def has(name):
    return "!String.IsEmpty(ListItem.Property(%s))" % name


def textbox(left, top, width, height, extra=""):
    """An item's title, over as many lines as it needs."""
    return ('<control type="textbox"><left>%d</left><top>%d</top><width>%d</width>'
            '<height>%d</height><font>font13</font><textcolor>%s</textcolor>'
            '<align>center</align><aligny>center</aligny>%s'
            '<label>[B]$INFO[ListItem.Label][/B]</label></control>'
            % (left, top, width, height, WHITE, extra))


def outline(left, top, width, height, focus):
    return image(left - 7, top - 7, width + 14, height + 14, "focus.png", TEAL, border=24,
                 extra=visible(focus))


def grow(x, y, focus):
    """Enlarge a focused card a little around its middle."""
    return ('<animation effect="zoom" start="100" end="105" center="%d,%d" time="150" '
            'tween="sine" condition="%s">Conditional</animation>' % (x, y, focus))


def tile_layouts(list_id):
    x, y, width, height = CARD_LEFT, CARD_TOP, TILE_WIDTH, TILE_HEIGHT
    focus = "Control.HasFocus(%d)" % list_id
    face = (image(x, y, width, height, "panel.png", "$INFO[ListItem.Property(tint)]", border=20)
            + textbox(x + 14, y + 8, width - 28, height - 16))
    size = 'width="%d" height="%d"' % (width + TILE_GAP, height + TILE_GAP)
    return ("<itemlayout %s>%s</itemlayout>\n<focusedlayout %s>"
            '<control type="group">%s%s%s</control></focusedlayout>'
            % (size, face, size, grow(x + width // 2, y + height // 2, focus), face,
               outline(x, y, width, height, focus)))


def card(list_id, focused):
    """One card: its picture, or a coloured tile with the title on it."""
    art, x, y = "ListItem.Art(thumb)", CARD_LEFT, CARD_TOP
    picture, tile = visible("!String.IsEmpty(%s)" % art), visible("String.IsEmpty(%s)" % art)
    focus = "Control.HasFocus(%d)" % list_id
    title_box = textbox(x + 12, y + 20, CARD - 24, CARD - 40, tile)
    parts = [
        image(x, y, CARD, CARD, "card.png", RAISED, extra=picture),
        image(x, y, CARD, CARD, "$INFO[%s]" % art, diffuse="card.png",
              extra=picture + "<aspectratio>scale</aspectratio><fadetime>200</fadetime>"),
        image(x, y, CARD, CARD, "card.png", "$INFO[ListItem.Property(tint)]", extra=tile),
        title_box,
        # Badges: a favourite, what is playing, and what needs Premium.
        '<control type="group">%s%s%s</control>' % (
            visible(has("favorite")), image(x + CARD - 50, y + 10, 40, 40, "circle.png", "CC0B1B2B"),
            image(x + CARD - 42, y + 18, 24, 24, "icon-favorites.png", TEAL)),
        '<control type="group">%s%s%s</control>' % (
            visible(has("guide_id") + " + String.IsEqual(ListItem.Property(guide_id),"
                    "Window(Home).Property(tunein.guide_id))"),
            image(x + 10, y + 10, 40, 40, "circle.png", TEAL),
            image(x + 16, y + 16, 28, 28, "icon-playing.png", BACKGROUND)),
        '<control type="group">%s%s%s</control>' % (
            visible(has("premium")),
            image(x + 10, y + CARD - 44, 120, 34, "panel.png", "E60B1B2B", border=16),
            label(x + 10, y + CARD - 44, 120, 34, "Premium", "font10", TEAL, align="center")),
    ]
    if focused:
        parts.append(outline(x, y, CARD, CARD, focus))
    zoom = grow(x + CARD // 2, y + CARD // 2, focus) if focused else ""
    title = y + CARD + 13  # clear of the outline of the focused card
    # A focused title that does not fit scrolls.
    scroll = "<scroll>%s</scroll>" % (focus if focused else "false")
    return "\n".join(
        ['<control type="group">%s' % zoom] + parts + ["</control>"]
        + [label(x, title, CARD, 34, "$INFO[ListItem.Label]", extra=picture + scroll),
           label(x, title + 32, CARD, 28, "$INFO[ListItem.Label2]", "font10", GREY,
                 extra=picture)])


def layouts(list_id, height, top=0):
    """Card layouts; top leaves room above the card."""
    result = []
    for tag, focused in (("itemlayout", False), ("focusedlayout", True)):
        result.append('<%s width="%d" height="%d"><control type="group"><top>%d</top>\n%s\n'
                      "</control></%s>" % (tag, PITCH, height, top, card(list_id, focused), tag))
    return "\n".join(result)


def row(list_id):
    """A heading and the row under it.

    The row's list also covers its heading and the space the bar takes, and the group
    list overlaps them again (its itemgap). So scrolling to a row always shows its
    heading, and never leaves it behind the bar.
    """
    shown = visible("Integer.IsGreater(Container(%d).NumItems,0)" % list_id)
    return """
<control type="label" id="{heading}">
  <width>1200</width><height>{overlap}</height><textoffsetx>{left}</textoffsetx>
  <font>font13</font><textcolor>{white}</textcolor><aligny>top</aligny><label></label>
  {shown}
</control>
<control type="list" id="{list_id}">
  <left>0</left><width>{width}</width><height>{height}</height>
  <orientation>horizontal</orientation>
  <scrolltime tween="cubic" easing="out">300</scrolltime>
  <preloaditems>2</preloaditems>
  <onleft>100</onleft><onright>noop</onright>
  {shown}
{layouts}
</control>""".format(heading=list_id + 10, list_id=list_id, left=CARD_LEFT, overlap=BAR,
                     white=WHITE, width=WIDTH, height=ROW + BAR, shown=shown,
                     layouts=layouts(list_id, ROW + BAR, HEADING))


def sidebar_item(focused):
    current = "String.IsEqual(ListItem.Property(key),Window.Property(section))"
    has_focus = "Control.HasFocus(100)"
    icon = "$INFO[ListItem.Property(icon)]"
    parts = [image(24, 0, 252, 1, "white.png", RAISED, extra=visible(has("divider")))]
    if focused:
        parts.append(image(12, 4, SIDEBAR - 24, 56, "panel.png", TEAL, border=20,
                           extra=visible(has_focus)))
    # On the teal highlight the text is dark; the open section is teal; the rest grey.
    states = [(TEAL, "%s", current), (GREY, "%s", "!" + current)]
    if focused:
        states = [(BACKGROUND, "[B]%s[/B]", has_focus)] + [
            (colour, text, "%s + !%s" % (condition, has_focus))
            for colour, text, condition in states]
    for colour, text, condition in states:
        parts.append(image(32, 16, 32, 32, icon, colour, extra=visible(condition)))
        parts.append(label(80, 4, 200, 56, text % "$INFO[ListItem.Label]", colour=colour,
                           extra=visible(condition)))
    parts.append(image(0, 14, 5, 36, "white.png", TEAL, extra=visible(current)))
    return "\n".join(parts)


def button(control_id, left, icons, onleft, onright):
    """A round button in the bar. icons: (texture, condition) pairs."""
    focus = "Control.HasFocus(%d)" % control_id
    parts = ["""
<control type="button" id="{id}">
  <left>{left}</left><top>24</top><width>68</width><height>68</height><label></label>
  <texturefocus colordiffuse="{teal}">circle.png</texturefocus>
  <texturenofocus colordiffuse="{raised}">circle.png</texturenofocus>
  <onleft>{onleft}</onleft><onright>{onright}</onright>
  <onup condition="Control.IsVisible(400)">400</onup>
  <onup condition="Control.IsVisible(410)">410</onup>
  <onup condition="Control.IsVisible(300)">300</onup>
  <onup condition="Control.IsVisible(700)">100</onup>
</control>""".format(id=control_id, left=left, teal=TEAL, raised=RAISED, onleft=onleft,
                     onright=onright)]
    for texture, condition in icons:
        for colour, state in ((BACKGROUND, focus), (WHITE, "!" + focus)):
            shown = " + ".join(filter(None, (condition, state)))
            parts.append(image(left + 18, 42, 32, 32, texture, colour, extra=visible(shown)))
    return "".join(parts)


def bar():
    """Titles come from the service; Kodi's own fill in until it has some."""
    np = "Window(Home).Property(tunein.np.%s)"
    waiting = "String.IsEmpty(%s)" % (np % "title")
    ready = visible("!" + waiting)
    return """
<control type="group" id="600">
  <left>0</left><top>{top}</top><width>1920</width><height>{height}</height>
  <visible>Player.HasAudio</visible>
  <animation effect="slide" start="0,{height}" end="0,0" time="250" tween="cubic">Visible</animation>
""".format(top=1080 - BAR, height=BAR) + "\n".join([
        image(0, 0, 1920, BAR, "white.png", PANEL),
        image(0, 0, 1920, 2, "white.png", TEAL),
        image(24, 14, 88, 88, "card.png", RAISED),
        image(48, 38, 40, 40, "icon-music.png", GREY),
        image(24, 14, 88, 88, "$INFO[%s]" % (np % "image"), diffuse="card.png",
              extra="<aspectratio>scale</aspectratio>").replace(
                  'type="image"', 'type="image" id="601"'),
        label(136, 18, 1340, 44, "[B]$INFO[%s][/B]" % (np % "title"), "font13",
              control_id=602, extra=ready),
        label(136, 60, 1340, 36, "$INFO[%s]" % (np % "subtitle"), "font12", GREY,
              control_id=603, extra=ready),
        label(136, 18, 1340, 80, "[B]$INFO[MusicPlayer.Title][/B]", "font13",
              extra=visible(waiting)),
        button(604, 1620, [("icon-heart-outline.png", "")], 100, 605),
        button(605, 1712, [("icon-stop.png", "")], 604, 606),
        button(606, 1804, [("icon-play.png", "Player.Paused"),
                           ("icon-pause.png", "!Player.Paused")], 605, "noop"),
    ]) + "\n</control>"


def layout(name):
    return visible("String.IsEqual(Window.Property(layout),%s)" % name)


def panel(list_id, name, height, item_layouts):
    return """<control type="panel" id="%d">
  <left>%d</left><top>%d</top><width>%d</width><height>%d</height>
  <orientation>vertical</orientation>
  <scrolltime tween="cubic" easing="out">300</scrolltime>
  <preloaditems>2</preloaditems>
  <onleft>100</onleft><onright>noop</onright><onup>noop</onup><ondown>606</ondown>
  %s
%s
</control>""" % (list_id, LEFT, TOP, WIDTH, height, layout(name), item_layouts)


def render():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<!-- Written by tools/make_skin.py: change it there. -->
<window>
<defaultcontrol always="true">1</defaultcontrol>
<backgroundcolor>{background}</backgroundcolor>
<controls>
{backdrop}
<!-- Holds the focus for the moment before the lists have anything in them. -->
<control type="button" id="1">
  <left>-10</left><top>-10</top><width>1</width><height>1</height><label></label>
  <texturefocus>white.png</texturefocus><texturenofocus>white.png</texturenofocus>
  <onleft>100</onleft><onright>100</onright><onup>100</onup><ondown>100</ondown>
</control>
<control type="grouplist" id="300">
  <left>{left}</left><top>{top}</top><width>{width}</width><height>{height}</height>
  <orientation>vertical</orientation><itemgap>-{bar_height}</itemgap>
  <scrolltime tween="cubic" easing="out">300</scrolltime>
  <onleft>100</onleft><onright>noop</onright><onup>noop</onup><ondown>606</ondown>
  {shelves}
{rows}
</control>
{grid}
{tiles}
{message}
{sidebar}
<control type="list" id="100">
  <left>0</left><top>140</top><width>{side}</width><height>800</height>
  <orientation>vertical</orientation>
  <onup>noop</onup><ondown>606</ondown><onleft>noop</onleft>
  <onright condition="Control.IsVisible(400)">400</onright>
  <onright condition="Control.IsVisible(410)">410</onright>
  <onright condition="Control.IsVisible(300)">300</onright>
  <itemlayout width="{side}" height="64">
{item}
  </itemlayout>
  <focusedlayout width="{side}" height="64">
{focused_item}
  </focusedlayout>
</control>
{header}
<control type="group" id="500">
  <left>{busy_left}</left><top>470</top><width>96</width><height>96</height>
  <visible>!String.IsEmpty(Window.Property(busy))</visible>
  <animation effect="fade" start="0" end="100" delay="150" time="150">Visible</animation>
  {spinner}
</control>
{bar}
</controls>
</window>
"""
    text = xml.format(
        background=BACKGROUND, left=LEFT, top=TOP, width=WIDTH, height=1080 - TOP,
        # Only whole rows take the focus, and these heights leave them above the bar.
        grid=panel(400, "grid", 3 * GRID_ROW - 6, layouts(400, GRID_ROW)),
        tiles=panel(410, "tiles", 1080 - TOP, tile_layouts(410)),
        bar_height=BAR, side=SIDEBAR, shelves=layout("shelves"),
        backdrop=image(0, 0, 1920, 1080, "white.png", BACKGROUND),
        rows="\n".join(row(list_id) for list_id in ROWS),
        message=label(LEFT, 440, WIDTH - 60, 60, "", "font13", GREY, control_id=700,
                      align="center", extra=layout("message")),
        sidebar=image(0, 0, SIDEBAR, 1080, "white.png", PANEL),
        item=sidebar_item(False), focused_item=sidebar_item(True),
        header="\n".join([
            image(24, 40, 52, 52, "circle.png", TEAL),
            image(35, 51, 30, 30, "icon-play.png", BACKGROUND),
            label(90, 34, 200, 40, "[B]TuneIn Radio[/B]"),
            label(90, 68, 200, 28, "unofficial", "font10", GREY),
            label(LEFT + CARD_LEFT, 34, 1200, 60, "", "font14", control_id=200),
            label(1620, 34, 260, 60, "$INFO[System.Time]", "font13", GREY, align="right")]),
        busy_left=LEFT + WIDTH // 2 - 48,
        spinner=image(0, 0, 96, 96, "spinner.png", TEAL, extra=(
            '<animation effect="rotate" start="360" end="0" center="48,48" time="1000" '
            'loop="true" condition="true">Conditional</animation>')),
        bar=bar())
    return text


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
