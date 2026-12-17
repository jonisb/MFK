"""Builds the Kodi playable item for each of the three routes."""

import re
import sys
import urllib.parse
from datetime import date
from html.parser import HTMLParser

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

from resources.lib import settings

ROUTE_PLUGIN = "plugin"
ROUTE_STREAM = "stream"
ROUTE_HLS = "hls"
ROUTE_LOCAL = "local"

LABELS = {
    ROUTE_PLUGIN: "1. Via YouTube plugin",
    ROUTE_STREAM: "2. Server stream",
    ROUTE_HLS: "3. HLS (InputStream Adaptive)",
    ROUTE_LOCAL: "Local download",
}


def _yt_addon_id():
    return settings.yt_plugin_id()


def yt_plugin_installed():
    try:
        return bool(xbmc.getCondVisibility("System.HasAddon(%s)" % _yt_addon_id()))
    except Exception:
        return False


def plugin_url(video_id):
    return "plugin://%s/play/?video_id=%s" % (_yt_addon_id(), video_id)


def stream_url(base, video_id):
    return "%s/play/stream/%s.mp4" % (base.rstrip("/"), video_id)


def local_url(base, video_id):
    return "%s/play/local/%s.mp4" % (base.rstrip("/"), video_id)


_KODI_MARKUP = re.compile(r"\[/?(?:B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE|COLOR(?: [^\]]+)?)\]", re.I)
_KODI_BREAK = re.compile(r"\[CR\]", re.I)
_HTML_BREAKS = {"br", "div", "p", "li", "blockquote", "ul", "ol", "hr"}


class _DescriptionText(HTMLParser):
    """Extract text and preserve visible line breaks and URLs."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = tag
        elif not self.hidden and tag in _HTML_BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        elif not self.hidden and tag in _HTML_BREAKS and tag != "br":
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _text(value):
    if not isinstance(value, str) or value.strip().casefold() in {"", "none", "null"}:
        return ""
    parser = _DescriptionText()
    parser.feed(value)
    parser.close()
    text = _KODI_MARKUP.sub("", _KODI_BREAK.sub("\n", "".join(parser.parts)))
    return text.strip()


def _stats_line(video, *, compact=False):
    short = settings.short_stats()
    parts = []
    for key, label, glyph in (("view_count", "view", "▶"), ("like_count", "like", "♥"),
                              ("comment_count", "comment", "▬")):
        try:
            count = int(video.get(key))
        except (TypeError, ValueError, OverflowError):
            continue
        if count < 0:
            continue
        number = str(count)
        for divisor, suffix in ((10**12, "T"), (10**9, "B"), (10**6, "M"), (10**3, "K")):
            if count >= divisor:
                number = ("%.1f" % (count / divisor)).rstrip("0").rstrip(".") + suffix
                break
        if short:
            parts.append(f"{glyph} {number}")
        else:
            parts.append(f"{number} {label}{'' if count == 1 else 's'}")
    return (" " if compact else "   ").join(parts)


def is_mix_id(video_id):
    return isinstance(video_id, str) and len(video_id) == 13 and video_id.startswith("RD")


def _watch_url(video):
    video_id = str(video.get("video_id") or "")
    if len(video_id) == 11:
        return "https://youtu.be/" + video_id
    if is_mix_id(video_id):
        # A Mix ID prefixes the seed video ID with RD; use it as a playlist ID.
        return "https://www.youtube.com/watch?" + urllib.parse.urlencode(
            {"v": video_id[2:], "list": video_id}
        )
    return _text(video.get("webpage_url"))


def _with_watch_url(video, lines):
    url = _watch_url(video)
    if url:
        lines.extend(("--------", url))
    return "\n".join(lines)


def _mix_plot(video, title):
    title = " ".join(_text(title).split())
    suffix = " [Playlist]"
    if title.endswith(suffix):
        title = title[:-len(suffix)]
    title = title or video["video_id"]
    summary = "Playlist"
    preview = video.get("mix_preview") or {}
    count = preview.get("count")
    if type(count) is int and count >= 0:
        summary += " · %d %s" % (count, "video" if count == 1 else "videos")
    lines = ["[B]%s[/B]" % title, summary]
    for member in (preview.get("titles") or [])[:5]:
        name = " ".join(_text(member).split())
        if name:
            lines.append("· " + name)
    return _with_watch_url(video, lines), summary


def _plot(video, description):
    lines = []
    channel = " ".join(_text(video.get("channel_title")).split())
    if channel:
        lines.append("[B]%s[/B]" % channel)
    stats = _stats_line(video)
    if stats:
        lines.append(stats)
    for key in ("upload_date", "published_at"):
        try:
            published = date.fromisoformat(str(video.get(key) or "")[:10])
        except ValueError:
            continue
        lines.append("Uploaded: " + published.isoformat())
        break
    if description:
        lines.append(description)
    return _with_watch_url(video, lines)


def info_tag(v, title=None):
    """Map the server's metadata onto the info dict applied by apply_video_info().

    Every value is stringified (or a list of str for list-typed fields) so the
    dict stays a plain data description of the info screen; the conversions to
    the real types InfoTagVideo wants (int year/duration, list[str]) happen once
    in apply_video_info(). (`uniqueid` is not an info key; pass it separately.)
    """
    def s(val):
        return "" if val is None else str(val)

    if is_mix_id(v.get("video_id")):
        name = s(title or v.get("title") or v["video_id"])
        plot, outline = _mix_plot(v, name)
        return {"title": name, "mediatype": "video", "plot": plot,
                "plotoutline": outline, "code": v["video_id"]}

    description = _text(v.get("description"))
    info = {
        "title": s(title or v.get("title") or v.get("video_id")),
        "mediatype": "video",
        "plot": _plot(v, description),
    }
    if description:
        info["plotoutline"] = " ".join(description.split())[:200].rstrip()
    if v.get("duration_s"):
        info["duration"] = s(int(v["duration_s"]))
    if v.get("channel_title"):
        info["director"] = [s(v["channel_title"])]
        info["studio"] = [s(v["channel_title"])]
        info["artist"] = [s(v["channel_title"])]
        info["album"] = s(v["channel_title"])
    for key in ("upload_date", "published_at"):
        try:
            published = date.fromisoformat(str(v.get(key) or "")[:10])
        except ValueError:
            continue
        # Kodi's ListItem.setDateTimeRaw parses a 10-character date as
        # DD-MM-YYYY (year=substr(size-4), month=substr(3,4), day=substr(0,2)),
        # so an ISO "2026-11-23" here becomes day 20, month 6, year 1. Emit the
        # same format main._listing_info uses; ISO stays on `premiered`.
        if key == "upload_date":
            info["date"] = published.strftime("%d-%m-%Y")
        info["year"] = s(str(published.year))
        info["premiered"] = published.isoformat()
        break
    if v.get("categories"):
        info["genre"] = [s(g) for g in v["categories"]]
    if v.get("tags"):
        info["tag"] = [s(t) for t in v["tags"][:10]]
    if v.get("video_id"):
        info["code"] = s(v["video_id"])
    return info


def video_art(video, thumb=None):
    """Keep YouTube thumbnails out of Estuary's crop-to-fill poster slot."""
    # For a video with thumb but no poster, DialogVideoInfo shows the
    # thumb through ShiftThumbVar with aspectratio=keep.
    def usable(url):
        if not url:
            return False
        path = url.split('?')[0].split('#')[0].lower()
        return not path.endswith('.webp') and '/vi_webp/' not in path

    thumb = next((url for url in (video.get("kodi_thumb"), video.get("thumb"), thumb)
                  if usable(url)), None)
    art = {"thumb": thumb, "icon": thumb, "landscape": thumb} if thumb else {}
    for key in ("channel_banner", "channel_thumb"):
        image = video.get(key)
        if usable(image) and image not in (thumb, video.get("thumb"), video.get("kodi_thumb")):
            art["fanart"] = image
            break
    return art


_MAX_STREAM_DIMENSION = 2147483647  # CVideoInfoTag stream dimensions are C int


def _stream_dimension(value):
    """Return a positive dimension accepted by Kodi, or 0 when unavailable."""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not value.is_integer():
            return 0
        number = int(value)
    elif isinstance(value, str):
        text = value.strip()
        if not (text.isascii() and text.isdigit()):
            return 0
        number = int(text)
    else:
        return 0
    return number if 0 < number <= _MAX_STREAM_DIMENSION else 0


def _stream_codec(value):
    """Return a usable codec name, or '' when the payload has none."""
    if not isinstance(value, str):
        return ""
    codec = value.strip()
    return "" if codec.casefold() in ("", "none", "null") else codec


def video_stream_detail(video):
    """Build a VideoStreamDetail from width/height/vcodec, or None.

    Only known values are passed; absent fields keep the API's zero/empty
    defaults. With none of the three known, no stream is added (otherwise the
    info dialog would show an empty placeholder stream). `fps` is not passed:
    Kodi 21 and 22 InfoTagVideo/VideoStreamDetail have no fps field.
    """
    fields = {}
    width = _stream_dimension(video.get("width"))
    height = _stream_dimension(video.get("height"))
    codec = _stream_codec(video.get("vcodec"))
    if width:
        fields["width"] = width
    if height:
        fields["height"] = height
    if codec:
        fields["codec"] = codec
    if not fields:
        return None
    return xbmc.VideoStreamDetail(**fields)


# InfoTagVideo setters (Kodi Omega xbmc/interfaces/legacy/InfoTagVideo.h).
# ListItem.setInfo('video', ...) and ListItem.setUniqueIDs() are deprecated in
# Kodi 21; its replacements take real types instead of strings.
_TEXT_INFO_SETTERS = (
    ("title", "setTitle"),
    ("plot", "setPlot"),
    ("plotoutline", "setPlotOutline"),
    ("premiered", "setPremiered"),
    ("dateadded", "setDateAdded"),
    ("album", "setAlbum"),
    ("code", "setProductionCode"),
    ("mediatype", "setMediaType"),
)
_LIST_INFO_SETTERS = (
    ("genre", "setGenres"),
    ("tag", "setTags"),
    ("director", "setDirectors"),
    ("studio", "setStudios"),
    ("artist", "setArtists"),
)


def _info_text(value):
    """Return value when it is a non-empty str usable by a text setter."""
    return value if isinstance(value, str) and value else ""


def _info_list(value):
    """Return a list of non-empty strings for the list-typed setters."""
    if isinstance(value, str):
        return [value] if value else []
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _info_int(value):
    """Return value as a positive int (year, duration), or None when unknown.

    setInfo() parsed these keys with strtol() inside Kodi; InfoTagVideo wants a
    real int. Zero and negatives mean "unknown" and are left out so the setter
    is not called at all.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not value.is_integer():
            return None
        number = int(value)
    elif isinstance(value, str):
        text = value.strip()
        if not (text.isascii() and text.isdigit()):
            return None
        number = int(text)
    else:
        return None
    return number if number > 0 else None


def apply_video_info(li, info, unique_id=None, unique_id_type="youtube"):
    """Write an `info_tag()`-style dict onto the ListItem's live InfoTagVideo.

    This is the single place that knows how each info key maps to Kodi 21:
    text keys go through setTitle/setPlot/... (str), genre/tag/director/studio/
    artist through setGenres/setTags/setDirectors/setStudios/setArtists
    (list[str]), duration and year through setDuration/setYear (int).

    'date' is not an InfoTagVideo field: setInfo() routed it to the ListItem's
    own date/time (ListItem.cpp setDateTimeRaw, which parses DD-MM-YYYY), and
    only ListItem.setDateTime() still writes that value, so it is applied
    there. Missing or empty values are skipped instead of writing "" or 0.
    """
    tag = li.getVideoInfoTag()
    for key, setter in _TEXT_INFO_SETTERS:
        value = _info_text(info.get(key))
        if value:
            getattr(tag, setter)(value)
    for key, setter in _LIST_INFO_SETTERS:
        values = _info_list(info.get(key))
        if values:
            getattr(tag, setter)(values)
    for key, setter in (("duration", "setDuration"), ("year", "setYear")):
        number = _info_int(info.get(key))
        if number is not None:
            getattr(tag, setter)(number)
    date_time = _info_text(info.get("date"))
    if date_time:
        li.setDateTime(date_time)
    if unique_id:
        try:
            tag.setUniqueIDs({unique_id_type: str(unique_id)}, unique_id_type)
        except (AttributeError, TypeError):
            pass
    return li


def apply_video_stream(li, video):
    """Attach payload resolution/codec to the ListItem's live InfoTagVideo."""
    stream = video_stream_detail(video)
    if stream is not None:
        li.getVideoInfoTag().addVideoStream(stream)


def apply_metadata(li, video, thumb=None, title=None):
    """Populate art, InfoTagVideo, uniqueid, and webpage url on a ListItem."""
    li.setArt(video_art(video, thumb))
    if video.get("webpage_url"):
        li.setProperty("url", str(video["webpage_url"]))
    apply_video_info(li, info_tag(video, title=title), unique_id=video.get("video_id"))
    apply_video_stream(li, video)
    return li


def hls_listitem(base, video_id, title, thumb=None, video=None):
    """Route 3: our own HLS playlist, played by InputStream Adaptive.

    The server transcodes the prepared muxed file into TS segments, because
    YouTube's own m3u8 variants are video-only and InputStream parses those as
    "Type: live" then fails with "Cannot get the stream sample reader".
    """
    url = "%s/play/hls/%s.m3u8" % (base.rstrip("/"), video_id)
    li = xbmcgui.ListItem(label=title, path=url, offscreen=True)
    if video is not None:
        apply_metadata(li, video, thumb=thumb, title=title)
    else:
        li.setArt({key: value for key, value in video_art({}, thumb).items()
                   if key in ("thumb", "icon")})
    li.setProperty("IsPlayable", "true")
    li.setContentLookup(False)
    li.setMimeType("application/vnd.apple.mpegurl")
    if settings.get_enum("inputstream_hls") != 1:  # 0 = inputstream.adaptive, 1 = none
        li.setProperty("inputstream", "inputstream.adaptive")
        # manifest_type is deprecated in ISA 21.5+ (auto-detected); setting it
        # only logs a deprecation warning, so it is omitted here.
        li.setProperty(
            "inputstream.adaptive.stream_headers",
            "User-Agent=Kodi/21.0",
        )
    return li


def playable_listitem(base, video, route, thumb=None, title=None):
    """Return a ListItem for the requested route, or None if unusable."""
    vid = video["video_id"]
    label = title or video.get("title") or vid

    if route == ROUTE_PLUGIN:
        if not yt_plugin_installed():
            return None
        li = xbmcgui.ListItem(label=label, path=plugin_url(vid), offscreen=True)
        li.setArt({key: value for key, value in video_art(video, thumb).items()
                   if key in ("thumb", "icon")})
        apply_video_stream(li, video)
        li.setProperty("IsPlayable", "true")
        return li

    if route == ROUTE_STREAM:
        li = xbmcgui.ListItem(label=label, path=stream_url(base, vid), offscreen=True)
        apply_metadata(li, video, thumb=thumb, title=label)
        li.setProperty("IsPlayable", "true")
        li.setContentLookup(False)
        li.setMimeType("video/mp4")
        return li

    if route == ROUTE_HLS:
        return hls_listitem(base, vid, label, thumb, video=video)

    if route == ROUTE_LOCAL:
        if not video.get("download_path"):
            return None
        li = xbmcgui.ListItem(label=label, path=local_url(base, vid), offscreen=True)
        apply_metadata(li, video, thumb=thumb, title=label)
        li.setProperty("IsPlayable", "true")
        li.setContentLookup(False)
        li.setMimeType("video/mp4")
        return li

    return None


def choose_route(video):
    """Pick a route from settings, honouring prefer_local and availability."""
    prefer_local = settings.get_bool("prefer_local")
    if prefer_local and video.get("download_status") == "done":
        return ROUTE_LOCAL

    default = settings.get_enum("default_route")
    mapping = {1: ROUTE_PLUGIN, 2: ROUTE_STREAM, 3: ROUTE_HLS, 4: ROUTE_LOCAL}
    if default in mapping:
        return mapping[default]
    return "ask"


def route_order(first):
    """Order to try, for fallback."""
    order = [first]
    for r in (ROUTE_STREAM, ROUTE_HLS, ROUTE_PLUGIN):
        if r not in order:
            order.append(r)
    return order
