"""The FM web request header follows the current site build and URL."""

import ast
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import re
from time import monotonic
from types import SimpleNamespace
import unittest


SOURCE = (Path(__file__).parents[1] / "custom_components/football_hub/api/fm.py").read_text()
PROVIDER = next(node for node in ast.parse(SOURCE).body if isinstance(node, ast.ClassDef) and node.name == "FMProvider")
METHODS = [node for node in PROVIDER.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in {"_mas_header", "_mas_parameters"}]
NAMESPACE = {
    "asyncio": asyncio, "base64": base64, "hashlib": hashlib, "json": json,
    "monotonic": monotonic, "re": re, "time": lambda: 1_000,
    "aiohttp": SimpleNamespace(ClientTimeout=lambda **_: None),
    "FM_BASE": "https://www.fotmob.com", "FMProviderError": RuntimeError,
}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(name="Provider", bases=[], keywords=[], body=METHODS, decorator_list=[])], type_ignores=[])), "fm.py", "exec"), NAMESPACE)


class Response:
    status = 200

    def __init__(self, text):
        self.value = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def text(self):
        return self.value


class Session:
    def __init__(self):
        self.urls = []

    def get(self, url, **_):
        self.urls.append(url)
        if url.endswith("/en"):
            return Response('<script src="https://static.fotmob.com/_next/static/chunks/pages/_app-build.js"></script>')
        return Response('foo:"build-id",buildTime:"123"},o=u(`${JSON.stringify(n)}abcdef012345`)')


class HeaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_current_build_once_and_signs_each_request(self):
        provider = NAMESPACE["Provider"]()
        provider.session = Session()
        provider._mas_config = None
        provider._mas_config_until = 0
        provider._mas_lock = asyncio.Lock()
        config = await provider._mas_parameters()
        self.assertEqual(config, ("build-id", "123", "abcdef012345"))
        self.assertEqual(await provider._mas_parameters(), config)
        self.assertEqual(len(provider.session.urls), 2)

        header = provider._mas_header("/api/data/matches?date=20261205", config)
        payload = json.loads(base64.b64decode(header))
        self.assertEqual(payload["body"]["url"], "/api/data/matches?date=20261205")
        self.assertEqual(payload["body"]["code"], 1_000_000)
        self.assertEqual(len(payload["signature"]), 32)
        other = json.loads(base64.b64decode(provider._mas_header("/api/data/matchDetails?matchId=1", config)))
        self.assertNotEqual(other["signature"], payload["signature"])


if __name__ == "__main__":
    unittest.main()
