#!/usr/bin/env python3
import glob, ipaddress, json, os, socket, subprocess, sys, tempfile, time, urllib.parse, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from domain_name import check_domain  # noqa: E402

cf = aa = None


def load_cloudflare():
    global cf, aa
    import cf_domain
    import aa_site

    cf, aa = cf_domain, aa_site


PLACEHOLDER = "<!doctype html><meta charset=utf-8><title>%s</title><p>%s</p>"

USO = """Puts a domain we already own live on an aaPanel server: go.py <domain> [--site-dir DIR] [--profile P] [--ip IP]

It never buys: a domain that is not on our Cloudflare account yet is bought with comprar.py. Resumable and idempotent: rerun after any stop. Steps, each printed as one line:
  1 zone   the domain must already be a zone on our Cloudflare account
  2 vps    the one registered aaPanel profile (or --profile); its host is the A-record IP unless --ip is given
  3 site   create the site, publish --site-dir (or a placeholder page when the site is empty)
  4 dns    proxied A records for @ and www
  5 cert   Let's Encrypt, retried while DNS spreads
  6 verify HTTPS from outside
Exit codes: 0 live, 2 the domain is not ours, 5 no VPS registered, 6 several VPS (pass --profile), 7 a step failed.
"""


def say(step, msg):
    print("[%s] %s" % (step, msg), flush=True)


def stop(code, msg):
    print("STOP %d: %s" % (code, msg))
    sys.exit(code)


def has_zone(domain):
    s, d = cf.call("GET", "/zones?name=" + domain)
    return s == 200 and bool(d.get("result"))


def public_ip(host):
    try:
        ip = socket.gethostbyname(host)
    except OSError:
        return None
    return None if ipaddress.ip_address(ip).is_private or ip.startswith("100.") else ip


def cert_ok(domain, ip):
    cmd = (
        "echo | openssl s_client -connect %s:443 -servername %s 2>/dev/null | openssl x509 -noout -subject -checkend 1728000"
        % (ip, domain)
    )
    out = subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout
    return ("CN = " + domain) in out and "will not expire" in out


def pick_profile(want):
    names = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.expanduser("~/.config/aapanel/servers/*.json")))
    if want:
        if want not in names:
            stop(5, "no aaPanel profile %r; registered: %s" % (want, names or "none"))
        return want
    if not names:
        stop(
            5,
            "no VPS registered. Run ~/.agents/skills/aapanel/scripts/open-register-vps.sh and walk the person through it, then rerun.",
        )
    if len(names) > 1:
        stop(6, "several VPS registered (%s): ask which one, then pass --profile" % ", ".join(names))
    return names[0]


def zip_site(site_dir, zp):
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(site_dir):
            for f in files:
                full = os.path.join(base, f)
                z.write(full, os.path.relpath(full, site_dir))


def publish(p, h, domain, site_dir):
    root = "/www/wwwroot/" + domain
    if site_dir:
        zp = os.path.join(tempfile.mkdtemp(prefix="bd-"), "site.zip")
        zip_site(site_dir, zp)
        p.upload_unzip(root, zp)
        say("site", "published %s" % site_dir)
    else:
        names = [i.split(";")[0] for i in (p.listdir(root).get("FILES") or [])]
        if "index.html" not in names:
            p.save_file(root + "/index.html", PLACEHOLDER % (domain, domain))
            say("site", "placeholder page written (ready for the real files)")


def require_zone(domain):
    if not has_zone(domain):
        stop(2, "%s is not on our Cloudflare account and go.py does not buy: run comprar.py %s" % (domain, domain))
    say("zone", "%s on our Cloudflare account" % domain)


def find_vps(opt):
    profile = pick_profile(opt.get("--profile"))
    prof = json.load(open(os.path.expanduser("~/.config/aapanel/servers/%s.json" % profile)))
    ip = opt.get("--ip") or public_ip(urllib.parse.urlparse(prof["url"]).hostname)
    if not ip:
        stop(7, "cannot tell the VPS public IP from profile %s: pass --ip" % profile)
    say("vps", "profile %s, ip %s" % (profile, ip))
    return profile, ip


def point_dns(domain, ip):
    for line in subprocess.run(
        [sys.executable, "-I", os.path.join(HERE, "cf_domain.py"), "dns", domain, ip], capture_output=True, text=True
    ).stdout.splitlines():
        say("dns", line)


def ensure_cert(profile, domain, ip):
    for attempt in range(0 if cert_ok(domain, ip) else 6):
        r = subprocess.run(
            [sys.executable, "-I", os.path.join(HERE, "aa_site.py"), profile, "cert", domain],
            capture_output=True,
            text=True,
        )
        out = (r.stdout + r.stderr).strip()
        if "certificate installed" in out:
            say("cert", "installed")
            break
        say("cert", "try %d: %s" % (attempt + 1, out[:140]))
        time.sleep(20)
    else:
        if not cert_ok(domain, ip):
            stop(7, "certificate not issued; check the DNS records and rerun")
        say("cert", "already valid, kept")


def verify_live(domain):
    bad = 0
    for host in (domain, "www." + domain):
        r = subprocess.run(
            [
                "curl",
                "-s",
                "-m",
                "25",
                "-L",
                "-o",
                "/dev/null",
                "-w",
                "%{http_code} %{ssl_verify_result}",
                "https://%s/" % host,
            ],
            capture_output=True,
            text=True,
        ).stdout.strip()
        say("verify", "https://%s/ -> %s" % (host, r))
        bad += not r.startswith("200 0")
    if bad:
        stop(7, "verify not green (a 525 means set the Cloudflare SSL mode to Full); rerun to retry")


def main(a):
    if not a or a[0].startswith("-"):
        sys.exit(USO)
    try:
        domain = check_domain(a[0])
    except ValueError as error:
        stop(7, str(error))
    opt = dict(zip(a[1::2], a[2::2]))

    load_cloudflare()
    require_zone(domain)
    profile, ip = find_vps(opt)

    p, h = aa.login(profile)
    aa.main([profile, "ensure", domain])
    publish(p, h, domain, opt.get("--site-dir"))

    point_dns(domain, ip)
    ensure_cert(profile, domain, ip)
    verify_live(domain)
    say("done", "live: https://%s/" % domain)


if __name__ == "__main__":
    main(sys.argv[1:])
