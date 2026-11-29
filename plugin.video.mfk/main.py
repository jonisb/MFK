import sys

import xbmcplugin


HANDLE = int(sys.argv[1])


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
