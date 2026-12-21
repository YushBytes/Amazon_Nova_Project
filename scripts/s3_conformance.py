"""S3 conformance probe for the operations NovaFlow relies on (ADR 0023).

    python scripts/s3_conformance.py http://localhost:5000

Credentials come from AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY (for the
local stack: the NOVAFLOW_S3_* values in .env). Writes only to its own
bucket `novaflow-probe`. Each line prints the result; checks named
*_REJECT must show an error or a 4xx status."""
import sys, time, urllib.request, uuid
import boto3, requests
from botocore.config import Config
from botocore.exceptions import ClientError

import os
ep = sys.argv[1]
s3 = boto3.client("s3", endpoint_url=ep, region_name="us-east-1",
                  aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"], aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
                  config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))
B = "novaflow-probe"
res = {}
def check(name, fn):
    try:
        res[name] = fn()
    except Exception as e:
        res[name] = f"ERROR {type(e).__name__}: {str(e)[:160]}"
    print(f"{name}: {res[name]}")

def mk():
    try:
        s3.create_bucket(Bucket=B)
    except ClientError as e:
        if "Owned" not in str(e) and "Exists" not in str(e): raise
    return "ok"
check("create_bucket", mk)
check("versioning_on", lambda: s3.put_bucket_versioning(Bucket=B, VersioningConfiguration={"Status": "Enabled"})["ResponseMetadata"]["HTTPStatusCode"])
check("versioning_get", lambda: s3.get_bucket_versioning(Bucket=B).get("Status"))

def post(size, ctype="video/mp4", declared="video/mp4"):
    key = f"incoming/{uuid.uuid4().hex}/source.mp4"
    p = s3.generate_presigned_post(B, key, Fields={"Content-Type": declared},
        Conditions=[{"Content-Type": declared}, ["content-length-range", 1, 1000]], ExpiresIn=300)
    r = requests.post(p["url"], data=p["fields"], files={"file": ("x.mp4", b"x" * size, ctype)})
    return key, r.status_code
check("post_ok", lambda: post(500))
check("post_too_big_REJECT", lambda: post(5000))
def wrong_type():
    key = f"incoming/{uuid.uuid4().hex}/source.mp4"
    p = s3.generate_presigned_post(B, key, Fields={"Content-Type": "video/mp4"},
        Conditions=[{"Content-Type": "video/mp4"}, ["content-length-range", 1, 1000]], ExpiresIn=300)
    f = dict(p["fields"]); f["Content-Type"] = "text/html"
    return requests.post(p["url"], data=f, files={"file": ("x", b"x" * 10)}).status_code
check("post_wrong_type_REJECT", wrong_type)
def tampered_key():
    p = s3.generate_presigned_post(B, "incoming/a/source.mp4", Conditions=[["content-length-range", 1, 1000]], ExpiresIn=300)
    f = dict(p["fields"]); f["key"] = "sources/evil/source.mp4"
    return requests.post(p["url"], data=f, files={"file": ("x", b"x" * 10)}).status_code
check("post_tampered_key_REJECT", tampered_key)
def expired():
    p = s3.generate_presigned_post(B, "incoming/b/source.mp4", Conditions=[["content-length-range", 1, 1000]], ExpiresIn=1)
    time.sleep(3)
    return requests.post(p["url"], data=p["fields"], files={"file": ("x", b"x" * 10)}).status_code
check("post_expired_REJECT", expired)

key, _ = post(500)
h = s3.head_object(Bucket=B, Key=key)
check("head", lambda: (h["ContentLength"], h["ETag"], h.get("VersionId")))
check("copy_ifmatch_ok", lambda: s3.copy_object(Bucket=B, Key="sources/v1/source.mp4", CopySource={"Bucket": B, "Key": key},
      CopySourceIfMatch=h["ETag"], ServerSideEncryption="AES256", MetadataDirective="REPLACE", ContentType="video/mp4")["CopyObjectResult"]["ETag"])
check("copy_ifmatch_wrong_REJECT", lambda: s3.copy_object(Bucket=B, Key="sources/v2/source.mp4", CopySource={"Bucket": B, "Key": key},
      CopySourceIfMatch='"deadbeef"')["CopyObjectResult"])
fin = s3.head_object(Bucket=B, Key="sources/v1/source.mp4")
check("final_head", lambda: (fin["ETag"], fin.get("VersionId"), fin.get("ServerSideEncryption")))
check("get_ifmatch_ok", lambda: len(s3.get_object(Bucket=B, Key="sources/v1/source.mp4", IfMatch=fin["ETag"])["Body"].read()))
check("get_ifmatch_wrong_REJECT", lambda: s3.get_object(Bucket=B, Key="sources/v1/source.mp4", IfMatch='"nope"')["ContentLength"])
if fin.get("VersionId"):
    check("get_version", lambda: len(s3.get_object(Bucket=B, Key="sources/v1/source.mp4", VersionId=fin["VersionId"])["Body"].read()))
check("range", lambda: (s3.get_object(Bucket=B, Key="sources/v1/source.mp4", Range="bytes=0-9")["ContentRange"]))
check("put_sse", lambda: s3.put_object(Bucket=B, Key="frames/x/a1/1.jpg", Body=b"jpg", ServerSideEncryption="AES256", ContentType="image/jpeg")["ResponseMetadata"]["HTTPStatusCode"])
check("presigned_get", lambda: requests.get(s3.generate_presigned_url("get_object", Params={"Bucket": B, "Key": "frames/x/a1/1.jpg"}, ExpiresIn=60)).status_code)
check("anonymous_get_REJECT", lambda: requests.get(f"{ep}/{B}/frames/x/a1/1.jpg").status_code)
check("bad_signature_REJECT", lambda: boto3.client("s3", endpoint_url=ep, region_name="us-east-1", aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
      aws_secret_access_key="wrong", config=Config(s3={"addressing_style": "path"})).head_object(Bucket=B, Key="frames/x/a1/1.jpg")["ContentLength"])
check("delete", lambda: s3.delete_object(Bucket=B, Key="frames/x/a1/1.jpg")["ResponseMetadata"]["HTTPStatusCode"])
check("persist_marker", lambda: s3.put_object(Bucket=B, Key="persist/marker", Body=b"still here")["ResponseMetadata"]["HTTPStatusCode"])
