#!/usr/bin/env python3
"""Generate Capture.shortcut (unsigned plist), then sign it on a Mac with:

    shortcuts sign --mode anyone --input shortcut/Capture-unsigned.shortcut --output shortcut/Capture.shortcut

What the Shortcut does:
  0. If the shared input contains a URL (an Instagram reel, a video, an article), it uploads
     only the URL as inbox/<YYYYMMDD-HHMMSS>-<tag>.url and stops. Otherwise:
  1. Uses the shared image, or takes a screenshot if run with no input (Back Tap, Siri, icon).
  2. Asks for an optional one-word tag ("private" = delete the image right after extraction).
  3. Converts to JPEG without metadata (strips GPS/EXIF).
  4. PUTs it to https://api.github.com/repos/<owner/repo>/contents/inbox/<YYYYMMDD-HHMMSS>-<tag>.jpg

On import it asks three questions: the data repo (owner/name) and the fine-grained token.
No secrets are stored in this file.
"""
import plistlib
import uuid
from pathlib import Path

OUT = Path(__file__).resolve().parent / "Capture-unsigned.shortcut"
OBJ = "￼"


def u():
    return str(uuid.uuid4()).upper()


def out_ref(uid, name):
    return {"Type": "ActionOutput", "OutputUUID": uid, "OutputName": name}


def attachment(ref):
    return {"Value": ref, "WFSerializationType": "WFTextTokenAttachment"}


def token_string(parts):
    """parts: list of str or ref dicts -> WFTextTokenString."""
    s, att = "", {}
    for p in parts:
        if isinstance(p, str):
            s += p
        else:
            att[f"{{{len(s)}, 1}}"] = p
            s += OBJ
    return {"Value": {"string": s, "attachmentsByRange": att}, "WFSerializationType": "WFTextTokenString"}


def action(ident, **params):
    return {"WFWorkflowActionIdentifier": ident, "WFWorkflowActionParameters": params}


REPO, TOKEN, IMG = u(), u(), "CaptureImage"
ext_input = {"Type": "ExtensionInput"}
img_var = {"Type": "Variable", "VariableName": IMG}
HEADERS = lambda tok: {"Value": {"WFDictionaryFieldValueItems": [
    {"WFItemType": 0, "WFKey": token_string(["Authorization"]), "WFValue": token_string(["Bearer ", out_ref(tok, "Text")])},
    {"WFItemType": 0, "WFKey": token_string(["Accept"]), "WFValue": token_string(["application/vnd.github+json"])},
    {"WFItemType": 0, "WFKey": token_string(["Content-Type"]), "WFValue": token_string(["application/json"])},
]}, "WFSerializationType": "WFDictionaryFieldValue"}


def upload(payload_ref, payload_name, ext, prompt):
    """Ask tag -> timestamp -> base64 payload -> PUT inbox/<stamp>-<tag>.<ext> -> notify."""
    ask, date, b64, body = u(), u(), u(), u()
    return [
        action("is.workflow.actions.ask", UUID=ask, WFInputType="Text", WFAskActionPrompt=prompt, WFAskActionDefaultAnswer=""),
        action("is.workflow.actions.format.date", UUID=date, WFDateFormatStyle="Custom", WFDateFormat="yyyyMMdd-HHmmss",
               WFDate=token_string([{"Type": "CurrentDate"}])),
        action("is.workflow.actions.base64encode", UUID=b64, WFEncodeMode="Encode", WFBase64LineBreakMode="None",
               WFInput=attachment(out_ref(payload_ref, payload_name))),
        action("is.workflow.actions.gettext", UUID=body, WFTextActionText=token_string(
            ['{"message":"capture ', out_ref(date, "Formatted Date"), '","content":"', out_ref(b64, "Base64 Encoded"), '"}'])),
        action("is.workflow.actions.downloadurl", UUID=u(), WFHTTPMethod="PUT", ShowHeaders=True,
               WFURL=token_string(["https://api.github.com/repos/", out_ref(REPO, "Text"), "/contents/inbox/",
                                   out_ref(date, "Formatted Date"), "-", out_ref(ask, "Provided Input"), "." + ext]),
               WFHTTPHeaders=HEADERS(TOKEN), WFHTTPBodyType="File", WFRequestVariable=attachment(out_ref(body, "Text"))),
        action("is.workflow.actions.notification", WFNotificationActionTitle="Captured",
               WFNotificationActionBody=token_string(["Sent ", out_ref(date, "Formatted Date"), "." + ext + " to inbox"])),
    ]


URLS, URLTEXT, SHOT, CONV, G_URL, G_IMG = u(), u(), u(), u(), u(), u()
actions = [
    # 0, 1: config the import questions fill in
    action("is.workflow.actions.gettext", UUID=REPO, WFTextActionText="owner/capture-data"),
    action("is.workflow.actions.gettext", UUID=TOKEN, WFTextActionText="github_pat_paste_here"),
    # Shared a link (reel, video, article)? Send only the URL.
    action("is.workflow.actions.detect.link", UUID=URLS, WFInput=attachment(ext_input)),
    action("is.workflow.actions.conditional", GroupingIdentifier=G_URL, WFControlFlowMode=0, WFCondition=100,
           WFInput={"Type": "Variable", "Variable": attachment(out_ref(URLS, "URLs"))}),
    action("is.workflow.actions.gettext", UUID=URLTEXT, WFTextActionText=token_string([out_ref(URLS, "URLs")])),
    *upload(URLTEXT, "Text", "url", "Tag? (optional, one word)"),
    action("is.workflow.actions.conditional", GroupingIdentifier=G_URL, WFControlFlowMode=1),
    # Otherwise: the shared image, or a fresh screenshot when run with no input (Back Tap).
    action("is.workflow.actions.conditional", GroupingIdentifier=G_IMG, WFControlFlowMode=0, WFCondition=100,
           WFInput={"Type": "Variable", "Variable": attachment(ext_input)}),
    action("is.workflow.actions.setvariable", WFVariableName=IMG, WFInput=attachment(ext_input)),
    action("is.workflow.actions.conditional", GroupingIdentifier=G_IMG, WFControlFlowMode=1),
    action("is.workflow.actions.takescreenshot", UUID=SHOT),
    action("is.workflow.actions.setvariable", WFVariableName=IMG, WFInput=attachment(out_ref(SHOT, "Screenshot"))),
    action("is.workflow.actions.conditional", GroupingIdentifier=G_IMG, WFControlFlowMode=2),
    action("is.workflow.actions.image.convert", UUID=CONV, WFImageFormat="JPEG", WFImageCompressionQuality=0.8,
           WFImagePreserveMetadata=False, WFInput=attachment(img_var)),
    *upload(CONV, "Converted Image", "jpg", "Tag? (optional, one word; 'private' = discard image after extraction)"),
    action("is.workflow.actions.conditional", GroupingIdentifier=G_URL, WFControlFlowMode=2),
]

shortcut = {
    "WFWorkflowClientVersion": "2605.0.5",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4282601983, "WFWorkflowIconGlyphNumber": 59511},
    "WFWorkflowTypes": ["ActionExtension"],
    "WFWorkflowInputContentItemClasses": ["WFImageContentItem", "WFURLContentItem", "WFStringContentItem"],
    "WFWorkflowHasShortcutInputVariables": True,
    "WFWorkflowOutputContentItemClasses": [],
    "WFWorkflowImportQuestions": [
        {"ActionIndex": 0, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "owner/capture-data",
         "Text": "Your PRIVATE data repo, as owner/name"},
        {"ActionIndex": 1, "Category": "Parameter", "ParameterKey": "WFTextActionText", "DefaultValue": "",
         "Text": "Fine-grained GitHub token (Contents: read and write, that one repo only)"},
    ],
    "WFWorkflowActions": actions,
}

OUT.write_bytes(plistlib.dumps(shortcut, fmt=plistlib.FMT_BINARY))
print(f"wrote {OUT} ({len(actions)} actions)")
