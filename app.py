from flask import Flask, request, Response
import subprocess, os, logging

logging.basicConfig(level=logging.DEBUG)
log = logging.getLogger(__name__)

app = Flask(__name__)
KEYRING = "/keyring/pubring.gpg"
os.makedirs("/keyring", exist_ok=True)
os.makedirs("/root/.gnupg", exist_ok=True)
os.chmod("/root/.gnupg", 0o700)

def gpg(args, input=None):
    cmd = ["gpg", "--no-default-keyring", "--keyring", KEYRING] + args
    log.debug(f"GPG cmd: {cmd}")
    r = subprocess.run(cmd, capture_output=True, text=True, input=input)
    log.debug(f"GPG stdout: {r.stdout}")
    log.debug(f"GPG stderr: {r.stderr}")
    log.debug(f"GPG returncode: {r.returncode}")
    return r

def get_all_fingerprints():
    r = gpg(["--with-colons", "--fingerprint", "--list-keys"])
    fingerprints = []
    for line in r.stdout.splitlines():
        parts = line.split(":")
        if parts[0] == "fpr":
            fingerprints.append(parts[9])
    return fingerprints

def key_exists(new_fpr):
    existing = get_all_fingerprints()
    return new_fpr in existing

def get_fingerprint_from_input(keytext):
    tmp = "/tmp/tmp_verify.gpg"
    cmd = ["gpg", "--no-default-keyring", "--keyring", tmp,
           "--with-colons", "--with-fingerprint",
           "--import-options", "import-show", "--dry-run", "--import"]
    log.debug(f"Fingerprint cmd: {cmd}")
    r = subprocess.run(cmd, capture_output=True, text=True, input=keytext)
    log.debug(f"Fingerprint stdout: {r.stdout}")
    log.debug(f"Fingerprint stderr: {r.stderr}")
    log.debug(f"Fingerprint returncode: {r.returncode}")
    try:
        os.remove(tmp)
    except:
        pass
    for line in r.stdout.splitlines():
        parts = line.split(":")
        if parts[0] == "fpr":
            return parts[9]
    return None

def search_keys(query):
    query_lower = query.lower().lstrip("0x")
    r = gpg(["--with-colons", "--with-fingerprint", "--fingerprint", "--list-keys"])
    lines = r.stdout.splitlines()

    results = []
    current_pub = None
    current_fpr = None
    current_uids = []

    def flush():
        if current_pub and current_fpr:
            for uid in current_uids:
                if query_lower in uid.lower():
                    results.append((current_pub, current_fpr, current_uids))
                    return
            if query_lower in current_fpr.lower() or query_lower in current_pub[4].lower():
                results.append((current_pub, current_fpr, current_uids))

    for line in lines:
        parts = line.split(":")
        tag = parts[0]

        if tag == "pub":
            flush()
            current_pub = parts
            current_fpr = None
            current_uids = []
        elif tag == "fpr" and current_fpr is None:
            current_fpr = parts[9]
        elif tag == "uid":
            current_uids.append(parts[9])

    flush()
    return results

@app.route("/pks/add", methods=["POST"])
def add():
    key = request.form.get("keytext", "")
    log.debug(f"Received key length: {len(key)}")
    if not key.strip():
        return ("No key provided", 400)

    new_fpr = get_fingerprint_from_input(key)
    log.debug(f"Detected fingerprint: {new_fpr}")
    if new_fpr is None:
        return ("Invalid key", 400)

    if key_exists(new_fpr):
        log.debug("Key already exists, returning OK")
        return ("OK", 200)

    r = gpg(["--import"], input=key)
    return ("OK", 200) if r.returncode == 0 else (r.stderr, 400)

@app.route("/pks/lookup")
def lookup():
    op = request.args.get("op", "get")
    search = request.args.get("search", "").strip()
    log.debug(f"Lookup op={op} search={search}")

    if op == "get":
        r = gpg(["--armor", "--export", search])
        if r.stdout.strip():
            return Response(r.stdout, mimetype="application/pgp-keys")
        results = search_keys(search)
        if results:
            _, fpr, _ = results[0]
            r = gpg(["--armor", "--export", fpr])
            if r.stdout.strip():
                return Response(r.stdout, mimetype="application/pgp-keys")
        return Response("Key Not Found", status=404)

    elif op in ("index", "vindex"):
        results = search_keys(search)

        if not results:
            return Response("info:1:0\n", mimetype="text/plain")

        pub_lines = [f"info:1:{len(results)}"]

        for pub, fpr, uids in results:
            algo = pub[3]
            bits = pub[2]
            created = pub[5]
            pub_lines.append(f"pub:{fpr}:{algo}:{bits}:{created}::::")
            for uid in uids:
                pub_lines.append(f"uid:{uid}:{created}::::")

        return Response("\n".join(pub_lines) + "\n", mimetype="text/plain")

    return Response("Not implemented", status=501)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=11371)