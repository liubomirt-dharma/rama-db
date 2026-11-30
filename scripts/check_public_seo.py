"""Check the actual public Pages endpoints and every canonical URL listed in the sitemap."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

from build_seo import BASE

HOST = BASE.split("/rama-db/")[0]
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
AGENTS = {"curl": "curl (Rama DB public SEO check)",
          "Googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"}


class Metadata(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.canonical = []
        self.robots = []
        self.feed(body.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonical.append(a.get("href"))
        if tag == "meta" and (a.get("name") or "").lower() in {"robots", "googlebot", "bingbot"}:
            self.robots.append(a.get("content") or "")


def get(url, agent):
    with TemporaryDirectory() as directory:
        output = Path(directory)
        response = subprocess.run([
            "curl", "-q", "--silent", "--show-error", "--location", "--max-redirs", "4",
            "--proto", "=https", "--proto-redir", "=https", "--max-time", "25",
            "--retry", "1", "--user-agent", AGENTS[agent], "--compressed",
            "--dump-header", str(output/"headers"), "--output", str(output/"body"),
            "--write-out", "%{json}", url
        ], capture_output=True, text=True)
        if response.returncode:
            raise RuntimeError(response.stderr.strip())
        meta = json.loads(response.stdout)
        headers = (output/"headers").read_text(errors="replace").splitlines()
        flags = [h.partition(":")[2].strip() for h in headers if h.lower().startswith("x-robots-tag:")]
        return (meta["http_code"], (meta.get("content_type") or "").split(";")[0].lower(),
                meta["url_effective"], meta["num_redirects"], (output/"body").read_bytes(), flags)


def sitemap(body):
    root = ET.fromstring(body.decode("utf-8"))
    if root.tag != NS+"urlset" or len(root) == 0:
        raise ValueError("Expected nonempty Sitemap Protocol urlset")
    urls = []
    for entry in root:
        loc = entry.findall(NS+"loc")
        if entry.tag != NS+"url" or len(loc) != 1:
            raise ValueError("Invalid sitemap entry")
        url = loc[0].text or ""
        parts = urlsplit(url)
        if not url.startswith(BASE) or not url.endswith("/") or parts.query or parts.fragment:
            raise ValueError(f"Invalid project URL: {url}")
        urls.append(url)
    if len(set(urls)) != len(urls):
        raise ValueError("Duplicate sitemap URLs")
    return urls


def archive_hashes(path):
    if not path:
        return {}
    with tarfile.open(path) as tar:
        hashes = {}
        for entry in tar:
            name = entry.name.removeprefix("./")
            if entry.isfile() and (name.endswith("index.html") or name in {"sitemap.xml", "robots.txt"}):
                hashes[name] = sha256(tar.extractfile(entry).read()).digest()
        return hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--site", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, help="Write compact results for GitHub Actions")
    args = parser.parse_args()
    expected = (args.site/"sitemap.xml").read_bytes()
    local_urls = sitemap(expected)
    hashes = archive_hashes(args.archive)
    problems = []
    if args.archive and not hashes:
        problems.append("No SEO files found in Pages artifact")
    lines = ["| URL path | User-Agent | HTTP | MIME | Redirects | Response |",
             "|---|---|---:|---|---:|---|"]
    endpoints = [BASE, BASE+"sitemap.xml", BASE+"robots.txt", HOST+"/robots.txt", HOST+"/sitemap.xml"]
    responses = {}
    for url in endpoints:
        for agent in AGENTS:
            try:
                result = get(url, agent)
                code, mime, final, redirects, body, flags = result
                responses[url,agent] = result
                detail = body[:100].decode("utf-8", errors="replace").replace("\n"," ").replace("|"," ")
                if url.startswith(BASE):
                    file = url[len(BASE):] or "index.html"
                    mimetypes = {"sitemap.xml":{"application/xml","text/xml"}, "robots.txt":{"text/plain"}, "index.html":{"text/html"}}
                    if code != 200 or mime not in mimetypes[file] or final != url or redirects:
                        problems.append(f"{agent} {url}: HTTP {code}, {mime}, final {final}")
                    if file in {"robots.txt","sitemap.xml"} and body != (args.site/file).read_bytes():
                        problems.append(f"Published {file} differs from checkout")
                    if hashes and hashes.get(file) != sha256(body).digest():
                        problems.append(f"Published {file} differs from Pages artifact")
                    if file == "index.html" and body != (args.site/file).read_bytes():
                        problems.append("Published homepage differs from checkout")
                lines.append(f"| {urlsplit(url).path} | {agent} | {code} | {mime} | {redirects} | `{detail}` |")
            except (RuntimeError,ValueError) as error:
                problems.append(f"{agent} {url}: {error}")
    verified = []
    try:
        live_urls = sitemap(responses[BASE+"sitemap.xml","Googlebot"][4])
        if set(local_urls) != set(live_urls):
            problems.append("Published and local canonical URL sets differ")
        def check_page(url):
            code, mime, final, redirects, body, headers = get(url,"Googlebot")
            if code != 200 or mime != "text/html" or final != url or redirects:
                raise ValueError(f"HTTP {code}, {mime}, final {final}")
            tags = Metadata(body)
            flags = ",".join([*headers,*tags.robots]).lower().replace(",", " ").split()
            if tags.canonical != [url] or {"noindex","none"}.intersection(flags):
                raise ValueError("Invalid canonical or noindex directive")
            file = url[len(BASE):]+"index.html"
            if hashes and hashes.get(file) != sha256(body).digest():
                raise ValueError("HTML differs from the deployed artifact")
            return url
        with ThreadPoolExecutor(max_workers=4) as pool:
            tasks = [(url,pool.submit(check_page,url)) for url in live_urls]
            for url, task in tasks:
                try:
                    verified.append(task.result())
                except (RuntimeError,ValueError) as error:
                    problems.append(f"{url}: {error}")
    except (KeyError,ValueError,ET.ParseError) as error:
        problems.append(f"Cannot parse published sitemap: {error}")
    for ua in AGENTS:
        root = responses.get((HOST+"/robots.txt",ua))
        if not root:
            continue
        code, mime, final, _, body, _ = root
        if code == 200:
            if mime != "text/plain":
                problems.append(f"Root robots.txt returned {mime}")
            rules = RobotFileParser()
            rules.parse(body.decode("utf-8-sig").splitlines())
            for bot in ("Googlebot","Bingbot"):
                if any(not rules.can_fetch(bot,url) for url in [BASE+"sitemap.xml",*local_urls]):
                    problems.append(f"Root robots.txt restricts {bot}")
            lines.append(f"\nRoot robots.txt Sitemap directives ({ua}): {rules.site_maps() or []}")
        elif code not in (404,410):
            problems.append(f"Inspect root robots.txt: HTTP {code} at {final}")
    lines.extend(["", f"Canonical pages verified: {len(verified)}/{len(local_urls)}.",
                  f"Compared with downloaded Pages artifact: {bool(hashes)}.",
                  "", *[f"- {problem}" for problem in problems]])
    args.report.write_text("\n".join(lines)+"\n")
    if args.outputs:
        with args.outputs.open("a") as output:
            for key, url in zip(("home","map","robots","hostrobots","hostmap"), endpoints):
                values = []
                for agent in AGENTS:
                    if (url,agent) in responses:
                        code, mime, _, redirects, *_ = responses[url,agent]
                        values.append(f"{code} {mime} ({redirects} redirects)")
                    else:
                        values.append("connection failed")
                value = values[0] if values[0] == values[1] else " / ".join(values)
                print(f"{key}={value}",file=output)
            print(f"checked={len(verified)}/{len(local_urls)}",file=output)
            print(f"archive_files={len(hashes)}",file=output)
    print(args.report.read_text())
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
