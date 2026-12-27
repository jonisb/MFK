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

BASE = settings.server_url()
PER_PAGE = settings.per_page()


def log(msg, level=xbmc.LOGINFO):
    xbmc.log("[ytrecdb] %s" % msg, level)


# ───────────────────────── listing ─────────────────────────


def add_dir(label, params, icon=None, is_folder=True):
    url = BASE_URL + "?" + urllib.parse.urlencode(params)
    li = xbmcgui.ListItem(label=label, offscreen=True)
    if icon:
        li.setArt({"thumb": icon, "icon": icon})
    xbmcplugin.addDirectoryItem(HANDLE, url, li, isFolder=is_folder)


def show_main():
    add_dir("[B]Recommendations[/B]", {"action": "list"}, icon="DefaultVideoPlaylists.png")
    add_dir("Refresh feed from server", {"action": "refresh"}, icon="DefaultIconRefresh.png", is_folder=False)
    add_dir("Server status", {"action": "status"}, icon="DefaultIconInfo.png", is_folder=False)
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
        playback.apply_video_info(li, _listing_info(v), unique_id=vid)
        playback.apply_video_stream(li, v)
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


def do_refresh():
    api.notify("Refreshing feed…")
    try:
        res = api.post_json("/refresh", {}, timeout=120)
        api.notify("Fetched %s videos (%s new) via %s" %
                   (res.get("found"), res.get("new"), res.get("source")))
    except api.ServerError as exc:
        api.notify("Refresh failed: %s" % exc, time=6000)
        log("refresh failed: %s" % exc, xbmc.LOGERROR)
    xbmc.executebuiltin("Container.Refresh")


def do_status():
    try:
        h = api.get_json("/health")
    except api.ServerError as exc:
        api.notify("Server unreachable: %s" % exc, time=6000)
        return
    lf = h.get("last_fetch") or {}
    lines = [
        "Server: %s" % BASE,
        "Videos stored: %s" % h.get("counts", {}).get("videos"),
        "Downloaded: %s" % h.get("counts", {}).get("downloads"),
        "Last fetch: %s" % ("ok" if lf.get("ok") else lf.get("error") or "never"),
        "yt-dlp: %s | node: %s | ffmpeg: %s" % (
            h.get("tools", {}).get("yt_dlp"),
            h.get("tools", {}).get("node"),
            h.get("tools", {}).get("ffmpeg"),
        ),
    ]
    xbmcgui.Dialog().textviewer("Server status", "\n".join(lines))


def get_video(video_id):
    try:
        return api.get_json("/video/%s" % video_id)
    except api.ServerError as exc:
        api.notify("Could not load video: %s" % exc)
        return None


def play_video(video_id, forced_route=None, *, resolve=True):
    """Play via a resolver handle, or return a URL for a RunPlugin caller."""
    video = get_video(video_id)
    if not video:
        api.notify("Could not load video %s" % video_id)
        if resolve:
            xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        return

    thumb = video.get("kodi_thumb") or ""
    status = video.get("live_status")
    if status == "is_upcoming":
        api.notify("Upcoming live stream is not yet available", time=6000)
        if resolve:
            xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        return
    if status == "is_live" and forced_route != playback.ROUTE_PLUGIN:
        # A live stream cannot become a finished prepared MP4. Re-enter the
        # resolver for context-menu invocations so the ISA ListItem survives.
        if not resolve:
            return BASE_URL + "?" + urllib.parse.urlencode(
                {"action": "play", "video_id": video_id, "route": "live"}
            )
        try:
            manifest = api.get_json("/play/live/%s.json" % video_id, timeout=60).get("manifest_url")
            if not manifest:
                raise api.ServerError("no live HLS manifest")
            li = playback.hls_listitem(BASE, video_id, video.get("title") or video_id,
                                       thumb, video=video, manifest_url=manifest)
            api.notify("Live stream: using HLS")
            log("playing %s via live HLS" % video_id)
            xbmcplugin.setResolvedUrl(HANDLE, True, li)
            return
        except api.ServerError as exc:
            log("live HLS unavailable for %s: %s" % (video_id, exc), xbmc.LOGERROR)
            li = playback.playable_listitem(BASE, video, playback.ROUTE_PLUGIN, thumb=thumb)
            if li is not None:
                api.notify("Live HLS unavailable; using YouTube plugin", time=6000)
                xbmcplugin.setResolvedUrl(HANDLE, True, li)
                return
            api.notify("Live stream unavailable: %s" % exc, time=6000)
            xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
            return
    route = forced_route or playback.choose_route(video)

    if route == "ask":
        items = [
            playback.LABELS[playback.ROUTE_STREAM],
            playback.LABELS[playback.ROUTE_HLS],
            playback.LABELS[playback.ROUTE_PLUGIN],
        ]
        routes = [playback.ROUTE_STREAM, playback.ROUTE_HLS, playback.ROUTE_PLUGIN]
        if video.get("download_status") == "done":
            items.insert(0, playback.LABELS[playback.ROUTE_LOCAL])
            routes.insert(0, playback.ROUTE_LOCAL)
        idx = xbmcgui.Dialog().select(
            video.get("title") or video_id, items, preselect=0, useDetails=False
        )
        if idx < 0:
            if resolve:
                xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
            return
        route = routes[idx]

    order = playback.route_order(route)
    if forced_route or not settings.get_bool("route_fallback"):
        order = [route]

    last_err = None
    for r in order:
        if r in (playback.ROUTE_STREAM, playback.ROUTE_HLS):
            # The server muxes a cold video before answering /play/stream, and
            # Kodi's curl gives up after network.timeout (~20s). Wait for the
            # prepare here instead: the plugin resolver has no such deadline.
            try:
                api.post_json("/prepare/%s" % video_id, {}, timeout=320)
            except api.ServerError as exc:
                last_err = str(exc)
                log("prepare failed for %s: %s" % (video_id, exc), xbmc.LOGERROR)
                continue
        li = playback.playable_listitem(BASE, video, r, thumb=thumb)
        if li is None:
            last_err = "%s unavailable" % playback.LABELS.get(r, r)
            continue
        path = li.getPath()
        log("playing %s via %s -> %s" % (video_id, r, path))
        if resolve:
            xbmcplugin.setResolvedUrl(HANDLE, True, li)
            return
        if r in (playback.ROUTE_STREAM, playback.ROUTE_HLS, playback.ROUTE_LOCAL):
            # Re-enter the plugin resolver via PlayMedia(plugin://...) so Kodi
            # applies the full ListItem (InfoTag, art, uniqueid, mime, ISA props).
            return BASE_URL + "?" + urllib.parse.urlencode(
                {"action": "play", "video_id": video_id, "route": r}
            )
        return path

    api.notify("No usable playback route (%s)" % (last_err or "all failed"), time=6000)
    if resolve:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


# ───────────────────────── router ─────────────────────────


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
            elif action == "status":
                do_status()
            else:
                ADDON.openSettings()
                xbmc.executebuiltin("Container.Refresh")
        finally:
            if HANDLE >= 0:
                xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
    elif action in ("play", "ctx_play", "ctx_play_local"):
        video_id = PARAMS.get("video_id", "")
        route = playback.ROUTE_LOCAL if action == "ctx_play_local" else PARAMS.get("route")
        if action == "play" and HANDLE >= 0 and PARAMS.get("invocation") != "directory":
            play_video(video_id, route)
    else:
        show_main()


if __name__ == "__main__":
    main()
