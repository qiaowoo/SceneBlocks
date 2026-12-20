#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阿里云 OSS 上传助手（demo 版，公共读直链）。

环境变量：
  OSS_AK / OSS_SK / OSS_BUCKET / OSS_ENDPOINT
"""

from __future__ import annotations

import os

import oss2


def _bucket():
    ak = os.environ["OSS_AK"]
    sk = os.environ["OSS_SK"]
    bucket_name = os.environ["OSS_BUCKET"]
    endpoint = os.environ.get("OSS_ENDPOINT", "https://oss-cn-beijing.aliyuncs.com")
    auth = oss2.Auth(ak, sk)
    return oss2.Bucket(auth, endpoint, bucket_name), bucket_name, endpoint


def public_url(key: str) -> str:
    _, bucket_name, endpoint = _bucket()
    host = endpoint.replace("https://", "").replace("http://", "")
    return f"https://{bucket_name}.{host}/{key}"


def upload_bytes(key: str, data: bytes) -> str:
    bucket, _, _ = _bucket()
    bucket.put_object(key, data)
    return public_url(key)


def upload_file(key: str, path: str) -> str:
    bucket, _, _ = _bucket()
    bucket.put_object_from_file(key, path)
    return public_url(key)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("usage: python oss_client.py <local_file> <oss_key>", file=sys.stderr)
        raise SystemExit(2)
    url = upload_file(sys.argv[2], sys.argv[1])
    print(url)
