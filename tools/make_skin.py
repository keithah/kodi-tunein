"""Write the TuneIn interface's skin XML. Its twelve rows of cards differ only in their
ids, and Kodi gives an addon's window no way to repeat a piece of XML.

    python3 tools/make_skin.py

Ids are the ones window.py and dialogs.py use. The main window has rows 301-306 and
321-326, each heading its row + 10; the grid of cards 400; 410, a grid of flat tiles for
things that have no pictures; the list of searches 420; the account page 860-865. A profile
page is the rows with more above them: its header 900-912 and its list 920.
"""
from pathlib import Path

ADDON_ID = "plugin.audio.tuneinradio"
OUT = (Path(__file__).resolve().parent.parent / ADDON_ID / "resources" / "skins"
       / "Default" / "1080i")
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
HEADER, ART = 344, 300  # a profile's header, and the picture in it
LINE = 72  # from one line of a list to the next


def text(string_id):
    """One of the addon's own strings."""
    return "$ADDON[%s %d]" % (ADDON_ID, string_id)


def image(left, top, width, height, texture, colour="", border=0, extra="", diffuse="",
          fallback="", control_id=""):
    attributes = "".join(' %s="%s"' % pair for pair in (
        ("border", border), ("diffuse", diffuse), ("fallback", fallback)) if pair[1])
    tint = "<colordiffuse>%s</colordiffuse>" % colour if colour else ""
    return ('<control type="image"%s><left>%s</left><top>%s</top><width>%s</width>'
            '<height>%s</height>%s%s<texture%s>%s</texture></control>'
            % (' id="%s"' % control_id if control_id else "", left, top, width, height,
               tint, extra, attributes, texture))


def label(left, top, width, height, words, font="font12", colour=WHITE, extra="",
          control_id="", align="left"):
    return ('<control type="label"%s><left>%s</left><top>%s</top><width>%s</width>'
            '<height>%s</height><font>%s</font><textcolor>%s</textcolor><align>%s</align>'
            '<aligny>center</aligny>%s<label>%s</label></control>'
            % (' id="%s"' % control_id if control_id else "", left, top, width, height,
               font, colour, align, extra, words))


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


def playing():
    """The id is set before its stream opens, which may fail."""
    return ("Player.HasAudio + String.IsEqual(ListItem.Property(guide_id),"
            "Window(Home).Property(tunein.guide_id))")


def badges(x, y, width, height):
    """On a card's corners: a favourite, what is playing, and what cannot be played by all."""
    return "".join([
        '<control type="group">%s%s%s</control>' % (
            visible(has("favorite")),
            image(x + width - 50, y + 10, 40, 40, "circle.png", "CC0B1B2B"),
            image(x + width - 42, y + 18, 24, 24, "icon-favorites.png", TEAL)),
        '<control type="group">%s%s%s</control>' % (
            visible(has("guide_id") + " + " + playing()),
            image(x + 10, y + 10, 40, 40, "circle.png", TEAL),
            image(x + 16, y + 16, 28, 28, "icon-playing.png", BACKGROUND)),
    ] + ['<control type="group">%s%s%s</control>' % (
        visible(has(name)),
        image(x + 10, y + height - 44, badge_width, 34, "panel.png", "E60B1B2B", border=16),
        label(x + 10, y + height - 44, badge_width, 34, text(words), "font10", colour,
              align="center"))
        for name, words, badge_width, colour in (("premium", 30120, 120, TEAL),
                                                 ("unavailable", 30128, 160, GREY))])


def tile_layouts(list_id):
    x, y, width, height = CARD_LEFT, CARD_TOP, TILE_WIDTH, TILE_HEIGHT
    focus = "Control.HasFocus(%d)" % list_id
    face = (image(x, y, width, height, "panel.png", "$INFO[ListItem.Property(tint)]", border=20)
            + textbox(x + 14, y + 8, width - 28, height - 16) + badges(x, y, width, height))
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
        badges(x, y, CARD, CARD),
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


def line_layouts(list_id, width):
    """Lines of a list: a time or a picture, the title, and something short on the right."""
    focus = "Control.HasFocus(%d)" % list_id
    timed, height = has("time"), LINE - 8
    result = []
    for tag in ("itemlayout", "focusedlayout"):
        focused = tag == "focusedlayout"
        parts = [image(CARD_LEFT, 0, width, height, "panel.png", PANEL, border=20)]
        states = [(WHITE, GREY, TEAL, "")]
        if focused:
            parts.append(image(CARD_LEFT, 0, width, height, "panel.png", TEAL, border=20,
                               extra=visible(focus)))
            states = [(WHITE, GREY, TEAL, "!" + focus), (BACKGROUND,) * 3 + (focus,)]
        parts += [
            image(CARD_LEFT + 8, 8, 48, 48, "$INFO[ListItem.Art(thumb)]", diffuse="card.png",
                  extra="<aspectratio>scale</aspectratio>" + visible("!" + timed)),
            '<control type="group">%s%s%s</control>' % (
                visible(has("guide_id") + " + " + playing()),
                image(CARD_LEFT + 12, 12, 40, 40, "circle.png", TEAL),
                image(CARD_LEFT + 18, 18, 28, 28, "icon-playing.png", BACKGROUND))]
        for main, minor, accent, condition in states:
            def when(*others):
                conditions = " + ".join(filter(None, others + (condition,)))
                return visible(conditions) if conditions else ""
            scroll = "<scroll>%s</scroll>" % (focus if focused else "false")
            parts += [
                image(CARD_LEFT + 18, 18, 28, 28, "$INFO[ListItem.Property(icon)]", minor,
                      extra=when()),
                label(CARD_LEFT + 24, 0, 130, height, "$INFO[ListItem.Property(time)]",
                      colour=minor, extra=when(timed)),
                label(CARD_LEFT + 170, 0, width - 400, height, "$INFO[ListItem.Label]",
                      colour=main, extra=when(timed) + scroll),
                label(CARD_LEFT + 72, 0, width - 302, height, "$INFO[ListItem.Label]",
                      colour=main, extra=when("!" + timed) + scroll),
                label(CARD_LEFT + width - 214, 0, 140, height, "$INFO[ListItem.Label2]",
                      colour=accent, extra=when(), align="right"),
                image(CARD_LEFT + width - 48, 20, 24, 24, "icon-favorites.png", accent,
                      extra=when(has("favorite")))]
        result.append('<%s width="%d" height="%d">%s</%s>' % (
            tag, width + CARD_LEFT, LINE, "\n".join(parts), tag))
    return "\n".join(result)


def lines(control_id, left, top, count, extra):
    """A vertical list."""
    width = WIDTH - CARD_LEFT - 40
    return """<control type="list" id="%d">
  <left>%d</left><top>%d</top><width>%d</width><height>%d</height>
  <orientation>vertical</orientation>
  <scrolltime tween="cubic" easing="out">200</scrolltime>
  <onleft>100</onleft><onright>noop</onright>%s
%s
</control>""" % (control_id, left, top, width + CARD_LEFT, count * LINE, extra,
                 line_layouts(control_id, width))


def pill(control_id, width, icon, words, extra="", other_icon="", selected="", position=""):
    """A button with an icon and words. A radio button, because those can hold an icon,
    and another one (other_icon) while the condition `selected` is true."""
    radio = "".join(
        '<textureradio%s colordiffuse="%s">%s</textureradio%s>' % (state, colour, texture, state)
        for state, colour, texture in (
            ("onfocus", BACKGROUND, other_icon or icon), ("onnofocus", TEAL, other_icon or icon),
            ("offfocus", BACKGROUND, icon), ("offnofocus", WHITE, icon)))
    return """
<control type="radiobutton" id="%d">
  %s<width>%d</width><height>60</height>
  <texturefocus colordiffuse="%s" border="20">panel.png</texturefocus>
  <texturenofocus colordiffuse="%s" border="20">panel.png</texturenofocus>
  %s<radioposx>22</radioposx><radioposy>16</radioposy>
  <radiowidth>28</radiowidth><radioheight>28</radioheight>
  <font>font12</font><textcolor>%s</textcolor><focusedcolor>%s</focusedcolor>
  <textoffsetx>66</textoffsetx><align>left</align><aligny>center</aligny>
  <label>%s</label><selected>%s</selected>%s
</control>""" % (control_id, position, width, TEAL, RAISED, radio, WHITE, BACKGROUND, words,
                 selected or "false", extra)


def go(direction, *targets):
    """Navigation in one direction. targets: (condition, id) pairs."""
    return "".join('<%s condition="%s">%s</%s>' % (direction, condition, target, direction)
                   for condition, target in targets)


def profile_header():
    """What a profile page has above its rows. Scrolls away with them."""
    down = go("ondown", ("Control.IsVisible(922)", 920),
              ("!Control.IsVisible(922) + Control.IsVisible(301)", 301),
              ("!Control.IsVisible(922) + !Control.IsVisible(301) + Player.HasAudio", 606))
    down += "<onup>noop</onup>"
    left = CARD_LEFT + ART + 40
    width = WIDTH - left - 60
    shown = "!String.IsEmpty(Window.Property(%s))"
    buttons = "".join([
        pill(910, 190, "icon-play.png", text(30020), down + visible(shown % "can_play")),
        pill(911, 356, "icon-heart-outline.png", "$INFO[Window.Property(favorite_label)]",
             down + visible(shown % "can_favorite"), "icon-favorites.png",
             shown % "favorite"),
        pill(912, 256, "icon-recents.png", text(30033), down + visible(shown % "has_schedule"),
             selected=shown % "schedule_open")])
    return """
<control type="group" id="950">
  <width>%d</width><height>%d</height><defaultcontrol>951</defaultcontrol>
  %s
%s
<control type="textbox" id="903">
  <left>%d</left><top>116</top><width>%d</width><height>102</height>
  <font>font12</font><textcolor>%s</textcolor><align>left</align><label></label>
  <autoscroll delay="6000" time="3000" repeat="8000">true</autoscroll>
</control>
<control type="grouplist" id="951">
  <left>%d</left><top>%d</top><width>%d</width><height>60</height>
  <orientation>horizontal</orientation><itemgap>16</itemgap>
  <onleft>100</onleft><onright>noop</onright>
  %s
</control>
</control>""" % (WIDTH, HEADER + BAR, layout("profile"), "\n".join([
        image(CARD_LEFT, CARD_TOP, ART, ART, "card.png", RAISED),
        image(CARD_LEFT + 90, CARD_TOP + 90, 120, 120, "icon-music.png", GREY),
        image(CARD_LEFT, CARD_TOP, ART, ART, "", diffuse="card.png", control_id=900,
              extra="<aspectratio>scale</aspectratio><fadetime>200</fadetime>"),
        label(left, 10, width, 56, "", "font14", control_id=901, extra="<scroll>true</scroll>"),
        label(left, 66, width, 40, "", "font12", TEAL, control_id=902,
              extra="<scroll>true</scroll>")]),
                 left, width, GREY, left, CARD_TOP + ART - 60, width, buttons)


def profile_list():
    """A show's episodes or a station's schedule."""
    count = 6
    height = HEADING + count * LINE
    moves = go("ondown", ("Control.IsVisible(301)", 301),
               ("!Control.IsVisible(301) + Player.HasAudio", 606)) + "<onup>951</onup>"
    return """
<control type="group" id="922">
  <width>%d</width><height>%d</height><defaultcontrol>920</defaultcontrol>
  <visible>%s + Integer.IsGreater(Container(920).NumItems,0)</visible>
%s
%s
</control>""" % (WIDTH, height + BAR, "String.IsEqual(Window.Property(layout),profile)",
                 label(CARD_LEFT, 0, 1200, HEADING - 8, "", "font13", control_id=921),
                 lines(920, 0, HEADING, count, moves))


def account_page():
    shown = "%sString.IsEmpty(Window.Property(signed_in))"
    signed_out, signed_in = visible(shown % ""), visible(shown % "!")
    width = 1000
    return """
<control type="group" id="860">
  <left>%d</left><top>%d</top><defaultcontrol always="true">866</defaultcontrol>
  %s
%s
<control type="grouplist" id="866">
  <left>210</left><top>206</top><width>720</width><height>150</height>
  <orientation>vertical</orientation><itemgap>14</itemgap>
  <onleft>100</onleft><onright>noop</onright><onup>noop</onup><ondown>606</ondown>
  %s
</control>
</control>""" % (LEFT + CARD_LEFT, TOP + CARD_TOP, layout("account"), "\n".join([
        image(0, 0, width, 390, "panel.png", PANEL, border=20),
        image(40, 44, 130, 130, "circle.png", RAISED, extra=signed_out),
        image(40, 44, 130, 130, "circle.png", TEAL, extra=signed_in),
        image(70, 74, 70, 70, "icon-account.png", GREY, extra=signed_out),
        image(70, 74, 70, 70, "icon-account.png", BACKGROUND, extra=signed_in),
        label(210, 40, width - 250, 50, "", "font14", control_id=861),
        """<control type="textbox" id="862">
  <left>210</left><top>94</top><width>%d</width><height>90</height>
  <font>font12</font><textcolor>%s</textcolor><align>left</align><label></label>
</control>""" % (width - 250, GREY)]), "".join([
        pill(863, 720, "icon-link.png", text(30124), signed_out),
        pill(864, 720, "icon-account.png", text(30054), signed_out),
        pill(865, 720, "icon-account.png", text(30013), signed_in)]))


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
            (colour, form, "%s + !%s" % (condition, has_focus))
            for colour, form, condition in states]
    for colour, form, condition in states:
        parts.append(image(32, 16, 32, 32, icon, colour, extra=visible(condition)))
        parts.append(label(80, 4, 200, 56, form % "$INFO[ListItem.Label]", colour=colour,
                           extra=visible(condition)))
    parts.append(image(0, 14, 5, 36, "white.png", TEAL, extra=visible(current)))
    return "\n".join(parts)


# Where to go from the sidebar and the bar: whatever the page shows.
CONTENT = [("Control.IsVisible(%d)" % n, n) for n in (400, 410, 420, 300, 860)]


def button(control_id, left, icons, onleft, onright):
    """A round button in the bar. icons: (texture, condition) pairs."""
    focus = "Control.HasFocus(%d)" % control_id
    parts = ["""
<control type="button" id="{id}">
  <left>{left}</left><top>24</top><width>68</width><height>68</height><label></label>
  <texturefocus colordiffuse="{teal}">circle.png</texturefocus>
  <texturenofocus colordiffuse="{raised}">circle.png</texturenofocus>
  {onleft}<onright>{onright}</onright>
  {onup}
</control>""".format(id=control_id, left=left, teal=TEAL, raised=RAISED, onleft=onleft,
                     onright=onright, onup=go("onup", *CONTENT, ("Control.IsVisible(700)", 100)))]
    for texture, condition in icons:
        rest = TEAL if texture == "icon-favorites.png" else WHITE
        for colour, state in ((BACKGROUND, focus), (rest, "!" + focus)):
            shown = " + ".join(filter(None, (condition, state)))
            parts.append(image(left + 18, 42, 32, 32, texture, colour, extra=visible(shown)))
    return "".join(parts)


def bar():
    """Titles come from the service; Kodi's own fill in until it has some."""
    np = "Window(Home).Property(tunein.np.%s)"
    waiting = "String.IsEmpty(%s)" % (np % "title")
    ready = visible("!" + waiting)
    # The service forgets the id when something that is not TuneIn's plays.
    can = ("[!String.IsEmpty(Window.Property(playing_can_favorite)) + "
           "!String.IsEmpty(Window(Home).Property(tunein.guide_id))]")
    favorite = "!String.IsEmpty(Window.Property(playing_favorite))"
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
              extra="<aspectratio>scale</aspectratio>", control_id=601),
        label(136, 18, 1340, 44, "[B]$INFO[%s][/B]" % (np % "title"), "font13",
              control_id=602, extra=ready),
        label(136, 60, 1340, 36, "$INFO[%s]" % (np % "subtitle"), "font12", GREY,
              control_id=603, extra=ready),
        label(136, 18, 1340, 80, "[B]$INFO[Player.Title][/B]", "font13",
              extra=visible(waiting)),
        # Only stations and shows can be favourites, so not for an episode.
        '<control type="group">%s%s</control>' % (visible(can), button(
            604, 1620, [("icon-heart-outline.png", "!" + favorite),
                        ("icon-favorites.png", favorite)], "<onleft>100</onleft>", 605)),
        button(605, 1712, [("icon-stop.png", "")],
               go("onleft", (can, 604), ("!" + can, 100)), 606),
        button(606, 1804, [("icon-play.png", "Player.Paused"),
                           ("icon-pause.png", "!Player.Paused")], "<onleft>605</onleft>",
               "noop"),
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
{profile}
{rows}
</control>
{grid}
{tiles}
{searches}
{account}
{message}
{sidebar}
<control type="list" id="100">
  <left>0</left><top>140</top><width>{side}</width><height>800</height>
  <orientation>vertical</orientation>
  <onup>noop</onup><ondown>606</ondown><onleft>noop</onleft>
  {onright}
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
    return xml.format(
        background=BACKGROUND, left=LEFT, top=TOP, width=WIDTH, height=1080 - TOP,
        # Only whole rows take the focus, and these heights leave them above the bar.
        grid=panel(400, "grid", 3 * GRID_ROW - 6, layouts(400, GRID_ROW)),
        tiles=panel(410, "tiles", 1080 - TOP, tile_layouts(410)),
        bar_height=BAR, side=SIDEBAR, onright=go("onright", *CONTENT),
        shelves=visible("String.IsEqual(Window.Property(layout),shelves) | "
                        "String.IsEqual(Window.Property(layout),profile)"),
        profile=profile_header() + profile_list(),
        searches=lines(420, LEFT, TOP + CARD_TOP, 11,
                       "<onup>noop</onup><ondown>606</ondown>" + layout("list")),
        account=account_page(),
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
            label(90, 68, 200, 28, text(30121), "font10", GREY),
            label(LEFT + CARD_LEFT, 34, 1200, 60, "", "font14", control_id=200),
            label(1620, 34, 260, 60, "$INFO[System.Time]", "font13", GREY, align="right")]),
        busy_left=LEFT + WIDTH // 2 - 48,
        spinner=image(0, 0, 96, 96, "spinner.png", TEAL, extra=(
            '<animation effect="rotate" start="360" end="0" center="48,48" time="1000" '
            'loop="true" condition="true">Conditional</animation>')),
        bar=bar())


def render_sign_in():
    """The dialog that shows a code to enter on TuneIn's website."""
    width, height = 1100, 700
    middle = width - 120
    buttons = "".join([
        pill(810, 680, "icon-account.png", text(30054),
             "<onleft>811</onleft><onright>811</onright>",
             position="<left>%d</left><top>%d</top>" % (50, height - 100)),
        pill(811, 300, "icon-close.png", "$INFO[Window.Property(cancel_label)]",
             "<onleft>810</onleft><onright>810</onright>",
             position="<left>%d</left><top>%d</top>" % (750, height - 100))])
    return """<?xml version="1.0" encoding="UTF-8"?>
<!-- Written by tools/make_skin.py: change it there. -->
<window>
<defaultcontrol always="true">811</defaultcontrol>
<controls>
%s
<control type="group">
  <left>%d</left><top>%d</top><width>%d</width><height>%d</height>
%s
%s
</control>
</controls>
</window>
""" % (image(0, 0, 1920, 1080, "white.png", "CC050D16"), (1920 - width) // 2,
       (1080 - height) // 2, width, height, "\n".join([
           image(0, 0, width, height, "panel.png", PANEL, border=20),
           label(60, 36, middle, 60, "[B]%s[/B]" % text(30052), "font14", align="center"),
           label(60, 118, middle, 40, text(30055), colour=GREY, align="center"),
           label(60, 158, middle, 56, "", "font14", TEAL, control_id=802, align="center"),
           label(60, 222, middle, 40, text(30056), colour=GREY, align="center"),
           image(230, 274, width - 460, 140, "panel.png", BACKGROUND, border=20),
           # Common skins have no font this large, so a smaller one is enlarged.
           label(60, 274, middle, 140, "", "font14", control_id=801, align="center", extra=(
               '<animation effect="zoom" start="220" end="220" center="%d,344" time="0" '
               'condition="true">Conditional</animation>' % (width // 2))),
           label(60, 428, middle, 36, text(30125), "font12", GREY, align="center"),
           label(60, 464, middle, 36, text(30057), "font12", GREY, align="center"),
           label(60, 522, middle, 44, "", "font13", control_id=803, align="center")]),
       buttons)


def render_all():
    """{file name: contents}"""
    return {"script-tunein-main.xml": render(), "script-tunein-signin.xml": render_sign_in()}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, contents in render_all().items():
        (OUT / name).write_text(contents, encoding="utf-8")
