#!/usr/bin/env python3
"""Draw the annotated token cards in docs/images (token-1-signin, token-2-jwt-svid, token-3-delegated).

usage: python3 tools/diagrams/token_cards.py TOKENS.txt [OUT_DIR]

TOKENS.txt is the output of `make show-tokens` (already scrubbed). Each card shows the
decoded header and payload line by line. The claims that a stage checks are highlighted
and joined by a numbered badge to a callout that says what the value means, who sets it
and which stage checks it. Export with tools/diagrams/export_png.py.
"""

import json
import re
import sys
from html import escape

CARD_X, CARD_W, ROW_H, WRAP = 40, 940, 30, 70      # a 20 px monospace character is about 12 px wide
CALL_X, CALL_W, LINE_H = 1160, 640, 26
COLOR = {"orange": ("#ED7100", "#FBD5B0"), "red": ("#DD344C", "#F7C6CE"), "green": ("#1D8102", "#BDD9B2")}
FONT = "fontFamily=Arial,Helvetica,sans-serif;"
MONO = "fontFamily=Courier New;"

CARDS = {
    "token-1-signin": dict(
        source="access_token", title="1. Alice's sign-in access token", sub="Issued by Amazon Cognito after the authorization code + PKCE sign-in",
        marks=[
            ("sub", "orange", ["sub: alice's user ID", "Set by: Cognito", "Checked by: copied into the delegated token as sub"]),
            ("cognito:groups", "green", ["cognito:groups: alice's groups", "Set by: Cognito", "The delegated token carries them too: the exchange includes openid"]),
            ("iss", "orange", ["iss: the user pool's issuer", "Set by: Cognito", "Checked by: mcp-authn (same issuer on the delegated token)"]),
            ("client_id", "red", ["client_id: the chat UI's app client; no aud claim", "Set by: Cognito", "No aud: the gateway's audience check is skipped, so mcp-delegation",
                                  "checks aud itself. Sent without exchange: 403"]),
            ("scope", "red", ["scope: what this token may be exchanged for", "Set by: the sign-in request and the app client",
                              "Checked by: Cognito token endpoint at exchange", "Mismatch: 'Requested scopes are not permitted'"]),
            ("exp", "green", ["exp: end of the sign-in token's life", "Set by: Cognito", "The delegated token expires with it; no refresh token"]),
        ]),
    "token-2-jwt-svid": dict(
        source="jwt_svid", title="2. The pod's JWT-SVID (actor token)", sub="Issued by AWS STS through EKS workload identity (IAM for agents), in preview",
        marks=[
            ("iss", "red", ["iss: the workload identity issuer", "Set by: EKS workload identity",
                            "Checked by: Cognito token endpoint (registered as identity", "provider eks-workload). Mismatch: 'Invalid actor token'"]),
            ("sub", "orange", ["sub: the pod's SPIFFE ID", "Set by: EKS, from the pod's service account (customer-agent)",
                               "Not pinned by Cognito. Copied to act.sub, which", "agentgateway mcp-delegation checks (403)"]),
            ("aud", "red", ["aud: cognito-actor", "Set by: the agent's request",
                            "Checked by: Cognito token endpoint (must match the identity", "provider's client ID). Mismatch: 'Invalid actor token'"]),
            ("exp", "green", ["exp, iat: valid for 5 minutes", "Set by: STS", "Every call returns a new token"]),
        ]),
    "token-3-delegated": dict(
        source="delegated", title="3. The delegated token the gateway receives", sub="Issued by Amazon Cognito: GetDerivedToken with alice's token and the pod's JWT-SVID",
        marks=[
            ("iss", "red", ["iss: the user pool's issuer", "Checked by: mcp-authn (signature through the pool's JWKS,", "issuer, expiry). Mismatch: 401"]),
            ("cognito:groups", "green", ["cognito:groups: alice's groups", "Set by: Cognito, because the exchange includes openid",
                                         "Checked by: mcp-tool-authz. initiate_return needs support"]),
            ("aud", "red", ["aud: mcp-gateway", "Set by: the exchange request", "Checked by: mcp-delegation. Mismatch: 403"]),
            ("act.sub", "red", ["act.sub: the pod's SPIFFE ID", "Set by: Cognito, copied from the JWT-SVID",
                                "Checked by: mcp-delegation. Another pod: 403"]),
            ("act.iss", "red", ["act.iss: the workload identity issuer", "Set by: Cognito, copied from the JWT-SVID",
                                "Checked by: mcp-delegation. Mismatch: 403"]),
            ("scope", "red", ["scope: openid and the tool scope", "Set by: the exchange request, limited to alice's scopes",
                              "Checked by: mcp-delegation: the tool scope must be present", "Without it: 403"]),
            ("exp", "orange", ["exp: one second before the sign-in token's", "Set by: Cognito. No refresh token",
                               "The agent exchanges again 120 s before it"]),
        ]),
}


def rows_for(token):
    """Pretty JSON lines as (text, path) with long lines wrapped; path is the dotted claim name."""
    lines = []

    def emit(text, path):
        while len(text) > WRAP:
            cut = text.rfind("/", 0, WRAP - 1) + 1 or WRAP
            lines.append((text[:cut], path))
            text = "      " + text[cut:]
        lines.append((text, path))

    def walk(obj, indent, prefix):
        items = list(obj.items())
        for i, (k, v) in enumerate(items):
            comma = "," if i < len(items) - 1 else ""
            path = f"{prefix}{k}"
            pad = " " * indent
            if isinstance(v, dict):
                lines.append((f'{pad}"{k}": {{', path))
                walk(v, indent + 2, path + ".")
                lines.append((f"{pad}}}{comma}", path))
            else:
                emit(f'{pad}"{k}": {json.dumps(v)}{comma}', path)

    lines.append(("header:", "_"))
    walk(token["header"], 2, "header.")
    lines.append(("payload:", "_"))
    walk({k: v for k, v in token["payload"].items()}, 2, "")
    if "expires_in" in token:
        lines.append((f'expires_in: {token["expires_in"]}   (response field)', "_"))
    lines.append(("signature: (cut)", "_"))
    return lines


class Svg:
    def __init__(self):
        self.cells, self.n = [], 1

    def add(self, value, style, x, y, w, h, extra=""):
        self.n += 1
        self.cells.append(f'<mxCell id="c{self.n}" value="{escape(value, quote=True)}" style="{style}" vertex="1" parent="1"{extra}>'
                          f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return f"c{self.n}"

    def edge(self, src, dst, color, points):
        self.n += 1
        pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
        self.cells.append(f'<mxCell id="c{self.n}" style="edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;endArrow=none;exitX=1;exitY=0.5;exitDx=0;exitDy=0;entryX=0;entryY=0.5;entryDx=0;entryDy=0;strokeColor={color};strokeWidth=2;" '
                          f'edge="1" parent="1" source="{src}" target="{dst}"><mxGeometry relative="1" as="geometry">'
                          f'<Array as="points">{pts}</Array></mxGeometry></mxCell>')


def draw(name, spec, token):
    s = Svg()
    rows = rows_for(token)
    top = 130
    card_h = top + len(rows) * ROW_H + 40
    marks = []
    for key, color, text in spec["marks"]:
        idx = [i for i, (_, p) in enumerate(rows) if p == key]
        assert idx, f"{name}: no row for {key}"
        marks.append((idx[0], idx[-1], color, text))
    marks.sort()
    # Callout positions: aligned to the band, pushed down so none overlap.
    y_next, placed = 20, []
    for first, last, color, text in marks:
        h = 24 + len(text) * LINE_H
        mid = top + (first + last + 1) * ROW_H / 2
        y = max(int(mid - h / 2), y_next)
        placed.append(y)
        y_next = y + h + 20
    card_h = max(card_h, y_next + 10)
    s.add("", "rounded=1;arcSize=2;html=1;whiteSpace=wrap;strokeColor=#232F3E;fillColor=#ffffff;strokeWidth=2;", CARD_X, 20, CARD_W, card_h - 20)
    s.add(f'<div style="font-size:22px;line-height:26px"><b>{escape(spec["title"])}</b></div>'
          f'<div style="font-size:18px;line-height:24px"><span style="color:#5F6B7A">{escape(spec["sub"])}</span></div>',
          f"html=1;whiteSpace=nowrap;strokeColor=none;fillColor=none;align=left;verticalAlign=top;fontColor=#232F3E;fontSize=14;{FONT}",
          CARD_X + 24, 36, CARD_W - 48, 56)
    for first, last, color, text in marks:                       # bands first, so text sits on top
        stroke, fill = COLOR[color]
        s.add("", f"html=1;strokeColor=none;fillColor={fill};", CARD_X + 12, top + first * ROW_H, CARD_W - 24, (last - first + 1) * ROW_H)
    for i, (text, _) in enumerate(rows):
        s.add(f'<span style="font-size:20px">{escape(text).replace(" ", "&nbsp;")}</span>',
              f"html=1;whiteSpace=nowrap;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontColor=#232F3E;{MONO}",
              CARD_X + 24, top + i * ROW_H, CARD_W - 48, ROW_H)
    for n, ((first, last, color, text), y) in enumerate(zip(marks, placed), 1):
        stroke, _ = COLOR[color]
        h = 24 + len(text) * LINE_H
        body = f'<div style="line-height:{LINE_H}px"><b>{escape(text[0])}</b>' + "".join(f"<br>{escape(t)}" for t in text[1:]) + "</div>"
        call = s.add(body, f"rounded=1;arcSize=6;html=1;whiteSpace=nowrap;strokeColor={stroke};fillColor=#ffffff;strokeWidth=2;align=left;verticalAlign=middle;"
                           f"spacingLeft=14;fontSize=18;fontColor=#232F3E;{FONT}", CALL_X, y, CALL_W, h)
        badge = s.add(f"<b>{n}</b>", f"ellipse;html=1;strokeColor=none;fillColor={stroke};fontColor=#ffffff;fontSize=16;align=center;verticalAlign=middle;{FONT}",
                      CARD_X + CARD_W + 10, int(top + (first + last + 1) * ROW_H / 2) - 14, 28, 28)
        by = int(top + (first + last + 1) * ROW_H / 2)
        # Edges that drop to a lower callout nest, so they never cross: the lower the band, the closer the drop.
        step = (len(marks) - n) if y + h // 2 >= by else n
        mid_x = CARD_X + CARD_W + 50 + step * 9
        s.edge(badge, call, stroke, [(mid_x, by), (mid_x, y + h // 2)])
    s.add("Decoded header and payload from a real run. Signature cut, identifiers replaced by placeholders.",
          f"html=1;whiteSpace=nowrap;strokeColor=none;fillColor=none;align=left;verticalAlign=top;fontColor=#5F6B7A;fontSize=16;{FONT}",
          CARD_X, card_h + 10, 1000, 24)
    # Badges are added after the card cells, so they draw above the bands; edges go last.
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<mxfile host="drawio" type="device"><diagram id="' + name + '" name="' + name + '">'
           '<mxGraphModel dx="0" dy="0" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="0" pageScale="1" '
           'pageWidth="1800" pageHeight="' + str(card_h + 60) + '" math="0" shadow="0" background="#ffffff"><root><mxCell id="0"/><mxCell id="1" parent="0"/>\n'
           + "\n".join(s.cells) + "\n</root></mxGraphModel></diagram></mxfile>\n")
    return xml


def main():
    text = open(sys.argv[1]).read()
    out = sys.argv[2] if len(sys.argv) > 2 else "docs/images"
    tokens = {k: json.loads(v) for k, v in re.findall(r"## (\w+)\n(.*?)(?=\n## |\Z)", text, re.S)}
    for name, spec in CARDS.items():
        with open(f"{out}/{name}.drawio", "w") as f:
            f.write(draw(name, spec, tokens[spec["source"]]))
        print("wrote", f"{out}/{name}.drawio")


if __name__ == "__main__":
    main()
