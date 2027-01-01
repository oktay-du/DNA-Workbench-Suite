"""Version-bound local compatibility repairs for DeepVariant's Python 3.10.

Keras code is unchanged; only the declared Python floor is backported after the
synthetic WGS comparison. Protobuf keeps its version and receives the upstream
Any recursion fix (protocolbuffers/protobuf PR 25239), with a source hash guard.
No locally modified wheel is distributed by DNA Workbench.
"""

import base64
import csv
import hashlib
import io
import importlib
import json
from pathlib import Path
import sys
import http.client
from urllib.parse import urlsplit
import zipfile

KERAS_URL = "https://files.pythonhosted.org/packages/8d/b3/c9b848bbdba18e765a8051917c0cc82585b64278ce87895f2e521a27438f/keras-3.15.1-py3-none-any.whl"
KERAS_SHA256 = "836460e480930acbd19bb7a17e62f9ecad40e8a9af9a651fc8d0586a96d27e20"
PROTOBUF_SHA256 = "01795eef8361486af4a29f0df8eace5e82f42d0fc286c2e4c6249bc31405a339"
OLD = """methodcaller(_WKTJSONMETHODS[full_name][1], value['value'], sub_message,
                   '{0}.value'.format(path))(
                       self)"""
NEW = """self.ConvertMessage(value['value'], sub_message, '{0}.value'.format(path))"""


def keras_wheel(destination):
    source_url = urlsplit(KERAS_URL)
    if (
        source_url.scheme != "https"
        or source_url.netloc != "files.pythonhosted.org"
        or not source_url.path.startswith("/packages/")
    ):
        raise ValueError("Unexpected package origin")
    client = http.client.HTTPSConnection("files.pythonhosted.org", timeout=60)
    try:
        client.request("GET", source_url.path)
        with client.getresponse() as response:
            if response.status != 200:
                raise ValueError("Unexpected package response")
            raw = response.read(4 * 1024**2 + 1)
    finally:
        client.close()
    if hashlib.sha256(raw).hexdigest() != KERAS_SHA256:
        raise ValueError("Keras wheel checksum mismatch")
    before = "keras-3.15.1.dist-info/"
    after = "keras-3.15.1+dnacp310.1.dist-info/"
    target = destination / "keras-3.15.1+dnacp310.1-py3-none-any.whl"
    records = []
    with (
        zipfile.ZipFile(io.BytesIO(raw)) as source,
        zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as output,
    ):
        for entry in source.infolist():
            name = entry.filename
            if name == before + "RECORD":
                continue
            data = source.read(entry)
            if name == before + "METADATA":
                if data.count(b"Requires-Python: >=3.11\n") != 1:
                    raise ValueError("Keras Python compatibility rule changed")
                data = data.replace(
                    b"Requires-Python: >=3.11\n", b"Requires-Python: >=3.10\n"
                )
                data = data.replace(
                    b"Version: 3.15.1\n", b"Version: 3.15.1+dnacp310.1\n"
                )
            if name.startswith(before):
                name = after + name[len(before) :]
            digest = (
                base64.urlsafe_b64encode(hashlib.sha256(data).digest())
                .rstrip(b"=")
                .decode()
            )
            records.append([name, "sha256=" + digest, str(len(data))])
            output.writestr(name, data)
        records.append([after + "RECORD", "", ""])
        record = io.StringIO(newline="")
        csv.writer(record).writerows(records)
        output.writestr(after + "RECORD", record.getvalue())
    return target


def patch_protobuf(path):
    raw = path.read_bytes()
    changed = raw.replace(OLD.encode(), NEW.encode())
    expected = hashlib.sha256(raw).hexdigest()
    if expected != PROTOBUF_SHA256 or raw.count(OLD.encode()) != 1:
        # A previous application of this exact fix is idempotent.
        original = raw.replace(NEW.encode(), OLD.encode())
        if hashlib.sha256(original).hexdigest() == PROTOBUF_SHA256:
            return hashlib.sha256(raw).hexdigest()
        raise ValueError("Unrecognized Protobuf source; refusing the local backport")
    path.write_bytes(changed)
    return hashlib.sha256(changed).hexdigest()


def main(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    wheel = keras_wheel(destination)
    from google.protobuf import json_format

    digest = patch_protobuf(Path(json_format.__file__))
    importlib.reload(json_format)
    verify_protobuf()
    receipt = {
        "keras_original_sha256": KERAS_SHA256,
        "keras_local_wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "protobuf_original_sha256": PROTOBUF_SHA256,
        "protobuf_patched_sha256": digest,
        "protobuf_recursion_regression": "passed",
        "protobuf_upstream_fix": "https://github.com/protocolbuffers/protobuf/pull/25239",
    }
    Path("/opt/deepvariant/dna-security-receipt.json").write_text(
        json.dumps(receipt, indent=2)
    )


def verify_protobuf():
    from google.protobuf import any_pb2, json_format, wrappers_pb2

    value = {
        "@type": "type.googleapis.com/google.protobuf.StringValue",
        "value": "synthetic",
    }
    shallow = json_format.ParseDict(value, any_pb2.Any(), max_recursion_depth=4)
    decoded = wrappers_pb2.StringValue()
    if not shallow.Unpack(decoded) or decoded.value != "synthetic":
        raise ValueError("Ordinary Protobuf Any decoding changed")
    for _ in range(8):
        value = {"@type": "type.googleapis.com/google.protobuf.Any", "value": value}
    try:
        json_format.ParseDict(value, any_pb2.Any(), max_recursion_depth=4)
    except json_format.ParseError:
        return
    raise ValueError("Protobuf Any recursion depth cap was bypassed")


if __name__ == "__main__":
    main(sys.argv[1])
