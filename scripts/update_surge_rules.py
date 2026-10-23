#!/usr/bin/env python3
"""Refresh and validate the split Surge lists. Python 3.10+, standard library only."""
import concurrent.futures
import datetime
import hashlib
import ipaddress
import json
import pathlib
import re
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'rules' / 'surge'
DOMAIN = {'DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD', 'DOMAIN-WILDCARD'}
OTHER = {'USER-AGENT', 'PROCESS-NAME', 'URL-REGEX', 'AND'}


def fetch(source):
    if 'inline' in source:
        text = source['inline']
    else:
        request = urllib.request.Request(source['source'], headers={'User-Agent': 'Loukyuu-cdn-surge-rules/1.0'})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    text = response.read().decode('utf-8-sig')
                break
            except OSError as error:
                if attempt == 2:
                    raise RuntimeError(f'Cannot refresh {source["name"]}: {source["source"]}') from error
                time.sleep(attempt + 1)
    digest = hashlib.sha256(text.encode()).hexdigest()
    if source.get('format') == 'openai-voice':
        payload = json.loads(text)
        lines = []
        for item in payload['prefixes']:
            for key, kind in [('ipv4Prefix', 'IP-CIDR'), ('ipv6Prefix', 'IP-CIDR6')]:
                if key in item:
                    lines.append(f'{kind},{item[key]},no-resolve')
        text = '\n'.join(lines)
    elif source.get('format') == 'v2fly':
        converted = []
        for raw in text.splitlines():
            value = raw.split('#', 1)[0].strip().split(' @', 1)[0]
            if not value:
                continue
            if value.startswith('full:'):
                converted.append('DOMAIN,' + value[5:])
            elif value == r'regexp:^chatgpt-async-webps-prod-\S+-\d+\.webpubsub\.azure\.com$':
                converted.append('DOMAIN-WILDCARD,chatgpt-async-webps-prod-*-*.webpubsub.azure.com')
            elif ':' in value:
                raise ValueError(f'Unsupported geosite entry in {source["name"]}: {value}')
            else:
                converted.append('DOMAIN-SUFFIX,' + value)
        text = '\n'.join(converted)
    return source, text, digest


def normalize(text, source):
    result = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(('#', ';', '//')):
            continue
        line = re.split(r'\s+//', line, maxsplit=1)[0].strip()
        # Telegram's final OR repeats the five preceding standalone ASN rules.
        if line.startswith('OR,') and set(re.findall(r'\(([A-Z-]+),', line)) == {'IP-ASN'}:
            continue
        if any(line == drop or line.startswith(drop + ',') for drop in source.get('drop', [])):
            continue
        result.append(line)
    result.extend(source.get('add', []))
    return result


def classify(line, source):
    kind, value = line.split(',', 1)
    flags = []
    if kind in DOMAIN:
        parts = value.split(',')
        value = parts[0].lower().rstrip('.')
        flags = parts[1:]
        if any(flag != 'extended-matching' for flag in flags):
            raise ValueError(f'Unsupported domain option: {line}')
        if kind == 'DOMAIN-SUFFIX' and any(c in value for c in '*?'):
            return [('domain', f'DOMAIN-WILDCARD,{value}'),
                    ('domain', f'DOMAIN-WILDCARD,*.{value}')]
        return [('domain', ','.join([kind, value] + flags))]
    if kind in {'IP-CIDR', 'IP-CIDR6', 'IP-ASN'}:
        parts = value.split(',')
        value, flags = parts[0], parts[1:]
        if any(flag != 'no-resolve' for flag in flags):
            raise ValueError(f'Unsupported IP option: {line}')
        mode = 'no-resolve' if source['no_resolve'] or 'no-resolve' in flags else 'resolve'
        if kind == 'IP-ASN':
            if not value.isdigit() or not 0 < int(value) < 2**32:
                raise ValueError(line)
            family = 'asn'
        else:
            network = ipaddress.ip_network(value, strict=False)
            if network.version != (6 if kind == 'IP-CIDR6' else 4):
                raise ValueError(line)
            value = str(network)
            family = 'ip'
        suffix = ',no-resolve' if mode == 'no-resolve' else ''
        return [(f'{family}/{mode}', f'{kind},{value}{suffix}')]
    if kind in OTHER:
        if line.count('(') != line.count(')'):
            raise ValueError(f'Unbalanced logical rule: {line}')
        return [('other', line)]
    raise ValueError(f'Unsupported rule type: {line}')


def main():
    manifest = json.loads((OUT / 'sources.json').read_text(encoding='utf-8'))
    for source in manifest['sources']:
        if any(char in source['policy'] for char in ',"\r\n') or '//' in source['policy']:
            raise ValueError(f'Invalid policy: {source["policy"]!r}')
    timestamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec='seconds')
    # Complete all network reads and validation before changing generated files.
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        fetched = list(pool.map(fetch, manifest['sources']))
    generated, references, audit, seen = {}, [], [], set()
    for source, text, digest in fetched:
        buckets, removed = {}, 0
        for line in normalize(text, source):
            for bucket, rule in classify(line, source):
                # First-match semantics: later identical rules cannot win, even
                # when they specify a different policy.
                key = (bucket, rule)
                if key in seen:
                    removed += 1
                    continue
                seen.add(key)
                buckets.setdefault(bucket, []).append(rule)
        for bucket, rules in buckets.items():
            relative = f'{bucket}/{source["name"]}.list'
            header = f'# Generated from {source["source"]}\n# Refreshed: {timestamp}\n# Entries: {len(rules)}\n'
            generated[relative] = header + '\n'.join(rules) + '\n'
            references.append((bucket, relative, source['policy']))
        audit.append({'name': source['name'], 'source': source['source'], 'sha256': digest,
                      'upstream_updated': re.findall(r'^#.*UPDATED.*$', text, re.M),
                      'counts': {key: len(value) for key, value in buckets.items()},
                      'exact_duplicates_removed': removed})
    lines = ['[Rule]', '# 1. Hostname / process / URL rules: no DNS lookup.']
    def append_reference(bucket, relative, policy):
        flag = ',no-resolve' if bucket.endswith('/no-resolve') else ''
        lines.append(f'RULE-SET,{manifest["base_url"]}{relative},"{policy}",update-interval=86400{flag}')
    for bucket, relative, policy in references:
        if bucket in {'domain', 'other'}:
            append_reference(bucket, relative, policy)
    lines += ['', '# 2. IP / ASN: never initiate DNS; literal or already resolved addresses only.']
    lines.extend(manifest['local_no_resolve'])
    for bucket, relative, policy in references:
        if bucket.endswith('/no-resolve'):
            append_reference(bucket, relative, policy)
    lines += ['', '# 3. IP / ASN: DNS allowed, specific local routes before general fallbacks.']
    lines.extend(manifest['local_resolve'])
    lines.append('RULE-SET,LAN,"🎯 全球直连"')
    for bucket, relative, policy in references:
        if bucket.endswith('/resolve'):
            append_reference(bucket, relative, policy)
    lines += manifest['final']
    generated['Default.Rule.conf'] = '\n'.join(lines) + '\n'
    generated['sources.lock.json'] = json.dumps({'refreshed_at': timestamp, 'sources': audit}, ensure_ascii=False, indent=2) + '\n'
    for relative, content in generated.items():
        target = OUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8', newline='\n')
    # Only remove obsolete generated lists, within this script's dedicated output folders.
    for family in ['domain', 'other', 'ip', 'asn']:
        for path in (OUT / family).rglob('*.list'):
            if path.relative_to(OUT).as_posix() not in generated:
                path.unlink()
    print(f'Validated {len(fetched)} sources; generated {len(references)} lists, {sum(sum(a["counts"].values()) for a in audit)} rules.')


if __name__ == '__main__':
    main()
