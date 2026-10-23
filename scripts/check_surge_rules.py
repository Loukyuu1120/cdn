"""Offline checks for generated list boundaries and important routing decisions."""
import fnmatch
import ipaddress
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1] / 'rules' / 'surge'


def load():
    rules, phase, count = [], 0, 0
    for line in (ROOT / 'Default.Rule.conf').read_text(encoding='utf-8').splitlines():
        if not line or line.startswith(('#', '[', 'FINAL,')):
            continue
        if line.startswith('RULE-SET,https:'):
            parts = line.split(',')
            assert len(parts) in (4, 5), line
            relative = parts[1].split('/rules/surge/', 1)[1]
            path, policy = ROOT / relative, parts[2].strip('"')
            assert path.is_file(), path
            current = 0 if relative.startswith(('domain/', 'other/')) else (1 if '/no-resolve/' in relative else 2)
            assert current >= phase, relative
            phase = current
            for rule in path.read_text(encoding='utf-8').splitlines():
                if not rule or rule.startswith('#'):
                    continue
                kind = rule.split(',', 1)[0]
                if relative.startswith('domain/'):
                    assert kind in {'DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD', 'DOMAIN-WILDCARD'}, rule
                elif relative.startswith('other/'):
                    assert kind in {'PROCESS-NAME', 'USER-AGENT', 'URL-REGEX', 'AND'}, rule
                elif relative.startswith('ip/'):
                    assert kind in {'IP-CIDR', 'IP-CIDR6'}, rule
                    ipaddress.ip_network(rule.split(',')[1])
                elif relative.startswith('asn/'):
                    assert kind == 'IP-ASN' and rule.split(',')[1].isdigit(), rule
                if '/no-resolve/' in relative:
                    assert rule.endswith(',no-resolve') and parts[-1] == 'no-resolve', rule
                if '/resolve/' in relative:
                    assert 'no-resolve' not in rule and 'no-resolve' not in parts, rule
                rules.append((rule, policy))
            count += 1
        else:
            parts = line.split(',')
            rules.append((','.join(parts[:2] + parts[3:]), parts[2].strip('"')))
    return rules, count


def hostname_policy(rules, host):
    for rule, policy in rules:
        kind, value = rule.split(',', 1)
        value = value.split(',')[0]
        if ((kind == 'DOMAIN' and host == value)
                or (kind == 'DOMAIN-SUFFIX' and (host == value or host.endswith('.' + value)))
                or (kind == 'DOMAIN-KEYWORD' and value in host)
                or (kind == 'DOMAIN-WILDCARD' and fnmatch.fnmatchcase(host, value))):
            return policy
        if kind == 'AND' and 'DOMAIN-KEYWORD,dl-' in rule and 'dl-' in host and 'pikpak' in host:
            return policy
    return None


def main():
    rules, count = load()
    cases = {
        'www.google.com': '🔰 节点选择', 'accounts.google.com': '🔰 节点选择',
        'mtalk.google.com': '🔰 节点选择', 'www.recaptcha.net': '🔰 节点选择',
        'dl.google.com': '🎯 全球直连', 'tools.google.com': '🎯 全球直连',
        'ocsp.pki.goog': '🎯 全球直连', 'crl.pki.goog': '🎯 全球直连',
        'gemini.google.com': '🤖 OpenAI', 'aistudio.google.com': '🤖 OpenAI',
        'notebooklm.google.com': '🤖 OpenAI', 'antigravity.google': '🤖 OpenAI',
        'api.openai.com': '🤖 OpenAI', 'chatgpt.com': '🤖 OpenAI',
        'oaistatsig.com': '🤖 OpenAI', 'claude.ai': '🤖 OpenAI',
        'claudeusercontent.com': '🤖 OpenAI', 'claude.app': '🤖 OpenAI',
        'api.stripe.com': None, 'js.stripe.com': '🤖 OpenAI',
        'dlsite.com': '🇯🇵 日本节点', 'arc.net': '🇺🇸 美国节点', 'cursor.sh': '🌸',
        'dl-a.mypikpak.com': 'DIRECT', 'api.mypikpak.com': '🇨🇳 台湾节点',
    }
    for host, expected in cases.items():
        actual = hostname_policy(rules, host)
        assert actual == expected, (host, expected, actual)
    for host, expected in [('192.168.0.114', '💗 kks'), ('192.168.0.18', 'DEVICE:MIKUMAC'),
                           ('192.168.50.20', 'DIRECT'), ('10.211.50.20', '🌐 PD_NET'),
                           ('10.211.55.16', 'DEVICE:MIKUMAC')]:
        actual = next((policy for rule, policy in rules
                       if rule.startswith(('IP-CIDR,', 'IP-CIDR6,'))
                       and ipaddress.ip_address(host) in ipaddress.ip_network(rule.split(',')[1])), None)
        assert actual == expected, (host, expected, actual)
    assert not any(rule.startswith('IP-ASN,20473') for rule, _ in rules)
    print(f'PASS: {count} lists, DNS ordering, {len(cases)} domain decisions, 5 local routes, removed broad ASN.')


if __name__ == '__main__':
    main()
