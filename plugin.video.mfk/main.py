import sys

import urllib.parse
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin


ADDON = xbmcaddon.Addon()
BASE_URL = sys.argv[0]
HANDLE = int(sys.argv[1])
PARAMS = dict(urllib.parse.parse_qsl(sys.argv[2][1:])) if len(sys.argv) > 2 else {}


def add_dir(label, params, icon=None, is_folder=True):
    url = BASE_URL + "?" + urllib.parse.urlencode(params)
    li = xbmcgui.ListItem(label=label, offscreen=True)
    if icon:
        li.setArt({"thumb": icon, "icon": icon})
    xbmcplugin.addDirectoryItem(HANDLE, url, li, isFolder=is_folder)

def show_main():
    add_dir("Settings", {"action": "settings"}, icon="DefaultIconSettings.png", is_folder=False)
    xbmcplugin.endOfDirectory(HANDLE)

def main():
    action = PARAMS.get("action", "main")
    if action == "main":
        show_main()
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
