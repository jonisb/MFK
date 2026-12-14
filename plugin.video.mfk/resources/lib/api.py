"""HTTP helper for the ytrec server. Kodi's Python has no requests, so urllib."""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from resources.lib import settings

BASE = settings.server_url()
TIMEOUT = settings.timeout()


class ServerError(RuntimeError):
    pass


def _url(path):
    if path.startswith("http"):
        return path
    return BASE + path


def get_json(path, timeout=None):
    url = _url(path)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        try:
            msg = json.loads(body).get("error") or body
        except Exception:
            msg = body or str(exc)
        raise ServerError("HTTP %s: %s" % (exc.code, msg))
    except urllib.error.URLError as exc:
        raise ServerError("cannot reach server at %s (%s)" % (BASE, exc.reason))
    except Exception as exc:
        raise ServerError(str(exc))


def post_json(path, data=None, timeout=None):
    url = _url(path)
    payload = json.dumps(data or {}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        raise ServerError("HTTP %s: %s" % (exc.code, body or exc))
    except urllib.error.URLError as exc:
        raise ServerError("cannot reach server at %s (%s)" % (BASE, exc.reason))
    except (OSError, ValueError) as exc:
        raise ServerError(str(exc)) from exc


def delete(path, timeout=None):
    url = _url(path)
    req = urllib.request.Request(url, method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ServerError("HTTP %s" % exc.code)
    except urllib.error.URLError as exc:
        raise ServerError("cannot reach server at %s (%s)" % (BASE, exc.reason))
    except (OSError, ValueError) as exc:
        raise ServerError(str(exc)) from exc


def abs_url(path):
    return _url(path)


def notify(msg, icon="info", time=4000):
    import xbmcgui

    xbmcgui.Dialog().notification("YouTube Recommendations", str(msg), icon, time=time)
