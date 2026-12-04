"""Normalize Slack channel links to a workspace ID and channel ID."""
import re
from urllib.parse import parse_qs, urlsplit

TEAM = r"T[A-Z0-9]{2,31}"
CHANNEL = r"[CG][A-Z0-9]{2,31}"


def channel_link(text, current_team):
    error = "Copy a Slack channel link, or open a channel in Slack and choose Pin current channel."
    if len(text) > 2048:
        raise ValueError(error)
    url = urlsplit(text.strip())
    team = channel = None
    if url.scheme == "https" and url.netloc == "app.slack.com":
        match = re.fullmatch(r"/client/(" + TEAM + ")/(" + CHANNEL + r")(?:/[^/]*)?/?", url.path)
        if match:
            team, channel = match.groups()
    elif url.scheme == "slack" and url.netloc == "channel" and not url.path:
        query = parse_qs(url.query)
        if len(query.get("team", [])) == len(query.get("id", [])) == 1:
            team, channel = query["team"][0], query["id"][0]
    elif url.scheme == "https" and re.fullmatch(r"[a-z0-9][a-z0-9-]*\.slack\.com", url.netloc):
        match = re.fullmatch(r"/archives/(" + CHANNEL + r")(?:/p[0-9]+)?/?", url.path)
        if match:
            team, channel = current_team(), match[1]
    if not team or not channel or not re.fullmatch(TEAM, team) or not re.fullmatch(CHANNEL, channel):
        raise ValueError(error)
    return {"route": f"/slack/channel/{team}/{channel}", "name": "Slack channel"}
