import hashlib


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:32]


def key_image_to_id(image_hash: str, version: str) -> str:
    return f"img2id:{version}:{image_hash}"


def key_query_to_comps(source: str, query: str, version: str) -> str:
    return f"q2comps:{source}:{version}:{_sha(query)}"


def key_url_to_parsed(source: str, url: str, version: str) -> str:
    return f"url2parsed:{source}:{version}:{_sha(url)}"
