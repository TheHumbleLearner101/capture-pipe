#!/usr/bin/env python3
"""Generate Capture.shortcut (unsigned plist), then sign it on a Mac with:

    shortcuts sign --mode anyone --input shortcut/Capture-unsigned.shortcut --output shortcut/Capture.shortcut

What the Shortcut does:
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
SHOT, ASK, DATE, CONV, B64, BODY, PUT, IFG = u(), u(), u(), u(), u(), u(), u(), u()
ext_input = {"Type": "ExtensionInput"}
img_var = {"Type": "Variable", "VariableName": IMG}

actions = [
    # 0: config the import questions fill in
    action("is.workflow.actions.gettext", UUID=REPO, WFTextActionText="owner/capture-data"),
    # 1
    action("is.workflow.actions.gettext", UUID=TOKEN, WFTextActionText="github_pat_paste_here"),
    # 2: If Shortcut Input has any value
    action("is.workflow.actions.conditional", GroupingIdentifier=IFG, WFControlFlowMode=0, WFCondition=100,
           WFInput={"Type": "Variable", "Variable": attachment(ext_input)}),
    action("is.workflow.actions.setvariable", WFVariableName=IMG, WFInput=attachment(ext_input)),
    # Otherwise
    action("is.workflow.actions.conditional", GroupingIdentifier=IFG, WFControlFlowMode=1),
    action("is.workflow.actions.takescreenshot", UUID=SHOT),
    action("is.workflow.actions.setvariable", WFVariableName=IMG, WFInput=attachment(out_ref(SHOT, "Screenshot"))),
    # End If
    action("is.workflow.actions.conditional", GroupingIdentifier=IFG, WFControlFlowMode=2),
    action("is.workflow.actions.ask", UUID=ASK, WFInputType="Text", WFAskActionPrompt="Tag? (optional, one word; 'private' = discard image after extraction)",
           WFAskActionDefaultAnswer=""),
    action("is.workflow.actions.format.date", UUID=DATE, WFDateFormatStyle="Custom", WFDateFormat="yyyyMMdd-HHmmss",
           WFDate=token_string([{"Type": "CurrentDate"}])),
    action("is.workflow.actions.image.convert", UUID=CONV, WFImageFormat="JPEG", WFImageCompressionQuality=0.8,
           WFImagePreserveMetadata=False, WFInput=attachment(img_var)),
    action("is.workflow.actions.base64encode", UUID=B64, WFEncodeMode="Encode", WFBase64LineBreakMode="None",
           WFInput=attachment(out_ref(CONV, "Converted Image"))),
    action("is.workflow.actions.gettext", UUID=BODY, WFTextActionText=token_string(
        ['{"message":"capture ', out_ref(DATE, "Formatted Date"), '","content":"', out_ref(B64, "Base64 Encoded"), '"}'])),
    action("is.workflow.actions.downloadurl", UUID=PUT, WFHTTPMethod="PUT", ShowHeaders=True,
           WFURL=token_string(["https://api.github.com/repos/", out_ref(REPO, "Text"), "/contents/inbox/",
                               out_ref(DATE, "Formatted Date"), "-", out_ref(ASK, "Provided Input"), ".jpg"]),
           WFHTTPHeaders={"Value": {"WFDictionaryFieldValueItems": [
               {"WFItemType": 0, "WFKey": token_string(["Authorization"]), "WFValue": token_string(["Bearer ", out_ref(TOKEN, "Text")])},
               {"WFItemType": 0, "WFKey": token_string(["Accept"]), "WFValue": token_string(["application/vnd.github+json"])},
               {"WFItemType": 0, "WFKey": token_string(["Content-Type"]), "WFValue": token_string(["application/json"])},
           ]}, "WFSerializationType": "WFDictionaryFieldValue"},
           WFHTTPBodyType="File", WFRequestVariable=attachment(out_ref(BODY, "Text"))),
    action("is.workflow.actions.notification", WFNotificationActionTitle="Captured",
           WFNotificationActionBody=token_string(["Sent ", out_ref(DATE, "Formatted Date"), " to inbox"])),
]

shortcut = {
    "WFWorkflowClientVersion": "2605.0.5",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4282601983, "WFWorkflowIconGlyphNumber": 59511},
    "WFWorkflowTypes": ["ActionExtension"],
    "WFWorkflowInputContentItemClasses": ["WFImageContentItem"],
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
