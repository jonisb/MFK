import sys
import urllib.parse
from datetime import date, datetime, timezone

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

from resources.lib import api, playback, settings

ADDON = xbmcaddon.Addon()
BASE_URL = sys.argv[0]
HANDLE = int(sys.argv[1])
PARAMS = dict(urllib.parse.parse_qsl(sys.argv[2][1:])) if len(sys.argv) > 2 else {}

PER_PAGE = settings.per_page()


def log(msg, level=xbmc.LOGINFO):
    xbmc.log("[ytrecdb] %s" % msg, level)


def add_dir(label, params, icon=None, is_folder=True):
    url = BASE_URL + "?" + urllib.parse.urlencode(params)
    li = xbmcgui.ListItem(label=label, offscreen=True)
    if icon:
        li.setArt({"thumb": icon, "icon": icon})
    xbmcplugin.addDirectoryItem(HANDLE, url, li, isFolder=is_folder)

def show_main():
    add_dir("[B]Recommendations[/B]", {"action": "list"}, icon="DefaultVideoPlaylists.png")
    add_dir("Settings", {"action": "settings"}, icon="DefaultIconSettings.png", is_folder=False)
    xbmcplugin.endOfDirectory(HANDLE)
def _info_tag(v):
    return playback.info_tag(v)


def _listing_info(v):
    info = _info_tag(v)
    info["title"] = info["title"] or v["video_id"]
    # Kodi reports unknown duration as zero; do not infer it from other fields.
    info.setdefault("duration", "0")

    for key in ("date", "year", "premiered"):
        info.pop(key, None)
    for key in ("upload_date", "published_at"):
        try:
            published = date.fromisoformat(str(v.get(key) or "")[:10])
        except ValueError:
            continue
        if key == "upload_date":
            # Kodi Omega ListItem.cpp:996-1006 parses DD-MM-YYYY into
            # m_dateTime; FileItem.cpp:752-754 exports a year-first sort key.
            info["date"] = published.strftime("%d-%m-%Y")
        info.update(year=str(published.year), premiered=published.isoformat())
        break

    first_seen = v.get("first_seen_at")
    if first_seen is not None:
        try:
            added = datetime.fromtimestamp(first_seen, tz=timezone.utc)
        except (TypeError, ValueError, OverflowError, OSError):
            pass
        else:
            info["dateadded"] = added.strftime("%Y-%m-%d %H:%M:%S")
    return info


def _label_extra(v):
    """Shared plot stats, shown in the list label."""
    stats = playback._stats_line(v, compact=True)
    return [stats] if stats else []


def show_videos(mix_id=None):
    try:
        if mix_id is None:
            data = api.get_json("/videos?limit=%d" % PER_PAGE)
        else:
            data = api.get_json('/mix/' + urllib.parse.quote(mix_id, safe=''), timeout=60)
    except api.ServerError as exc:
        log("listing failed: %s" % exc, xbmc.LOGERROR)
        if mix_id is not None:
            add_dir('Could not load this mix', {'action': 'noop'}, is_folder=False)
        else:
            api.notify("Server error: %s" % exc)
        xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=mix_id is None)
        return

    videos = data.get("videos") or []
    if not videos:
        if mix_id is not None:
            add_dir('No available videos in this mix', {'action': 'noop'}, is_folder=False)
        else:
            add_dir("No videos stored yet — run Refresh", {"action": "refresh"}, is_folder=False)
        xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=mix_id is None)
        return

    for v in videos:
        label = v.get("title") or v.get("video_id")
        vid = v['video_id']
        folder = playback.is_mix_id(vid)
        if folder:
            if not label.rstrip().endswith(' [Playlist]'):
                label += ' [Playlist]'
        else:
            extras = _label_extra(v)
            if extras:
                label = "%s [COLOR grey]%s[/COLOR]" % (label, " ".join(extras))

        dl = v.get("download_status")
        if dl == "done":
            label += " [COLOR lime](downloaded)[/COLOR]"
        elif dl in ("queued", "downloading"):
            label += " [COLOR yellow](downloading)[/COLOR]"
        elif dl == "error":
            label += " [COLOR red](download failed)[/COLOR]"

        li = xbmcgui.ListItem(label=label, offscreen=True)
        li.setArt(playback.video_art(v))
        li.setProperty("IsPlayable", "false" if folder else "true")
        if v.get("webpage_url"):
            li.setProperty("url", v["webpage_url"])
        li.setInfo("video", _listing_info(v))
        playback.apply_video_stream(li, v)
        if v.get("video_id"):
            # setInfo() rejects dicts; unique IDs go through their own call.
            try:
                li.setUniqueIDs({"youtube": v["video_id"]}, "youtube")
            except (AttributeError, TypeError):
                pass
        li.setContentLookup(False)

        url = BASE_URL + "?" + urllib.parse.urlencode(
            {"action": "mix" if folder else "play", "video_id": vid}
        )
        # Third positional arg IS the listitem; passing listitem= as well is a
        # TypeError in Kodi's Python binding.
        xbmcplugin.addDirectoryItem(HANDLE, url, li, isFolder=folder)

    xbmcplugin.setContent(HANDLE, "videos")
    # Keep the server's recommendation order as the initial default. Kodi
    # sorts the completed directory itself when a metadata sort is selected.
    for method in (
        xbmcplugin.SORT_METHOD_UNSORTED,
        xbmcplugin.SORT_METHOD_TITLE,
        xbmcplugin.SORT_METHOD_LABEL,
        xbmcplugin.SORT_METHOD_DATE,
        xbmcplugin.SORT_METHOD_VIDEO_YEAR,
        xbmcplugin.SORT_METHOD_DURATION,
        xbmcplugin.SORT_METHOD_STUDIO,
        xbmcplugin.SORT_METHOD_GENRE,
        xbmcplugin.SORT_METHOD_DATEADDED,
    ):
        # The default %T mask would replace the label and erase its stats.
        xbmcplugin.addSortMethod(HANDLE, method, labelMask="%L")
    if mix_id is None:
        xbmcplugin.endOfDirectory(HANDLE)
    else:
        xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)



def main():
    action = PARAMS.get("action", "main")
    if action == "main":
        show_main()
    elif action == "list":
        show_videos()
    elif action in ("refresh", "status", "settings"):
        # Non-listing actions still have to close the directory, or Kodi logs
        # "Error getting plugin://..." for a plugin call that returned no items.
        try:
            if action == "refresh":
                do_refresh()
            else:
                ADDON.openSettings()
                xbmc.executebuiltin("Container.Refresh")
        finally:
            if HANDLE >= 0:
                xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
    else:
        show_main()


if __name__ == "__main__":
    main()
