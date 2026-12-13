# Surge 分流规则

从 Default.conf 的启用规则迁移，保留自定义策略优先级，独立托管所有外部规则列表。
`Default.Rule.conf` 仅含 `[Rule]`，不含代理订阅、API 密钥、MITM 证书或其他配置段。

## 目录与解析行为

| 目录 | 内容 | 是否触发 DNS |
| --- | --- | --- |
| `domain/` | DOMAIN、DOMAIN-SUFFIX、DOMAIN-KEYWORD、DOMAIN-WILDCARD | 否 |
| `other/` | 进程、User-Agent、URL、仅包含域名条件的逻辑规则 | 否 |
| `ip/no-resolve/` | IPv4 / IPv6 地址段 | 否，仅匹配 IP 字面量或已有解析结果 |
| `ip/resolve/` | 允许触发解析的 IP 地址段（有条目时生成） | 是 |
| `asn/no-resolve/` | ASN | 否，仅匹配 IP 字面量或已有解析结果 |
| `asn/resolve/` | ASN | 是 |

未解析的域名先经过域名及其他不触发 DNS 的条件，再经过 no-resolve IP/ASN，最后才进入允许 DNS 的规则。
本次上游 IP 条目本身几乎都标有 no-resolve，因此不人为移除该标记来制造 `ip/resolve` 文件。
主配置中的局域网专用路由保留允许解析的版本，同时提前加入 no-resolve 版本，确保直接访问私有 IP 时也能先命中设备/桥接策略。
内置 `LAN` 是 Surge 自带动态集合，保留原生引用；中国 GEOIP 和 FINAL 保留在配置末尾。

## 来源与更新

`sources.json` 是来源和本地修正规则的定义；`sources.lock.json` 记录本次实际获取内容的 SHA-256、上游更新时间和去重后条数。
从上游当前主分支取回内容；注释中的旧 UPDATED 时间不等于获取了旧分支。

在仓库根目录执行：

```powershell
python scripts/update_surge_rules.py
python scripts/check_surge_rules.py
```

脚本先完成全部网络读取及规则校验，再写入生成文件。网络失败会重试，最终失败则不覆盖已有列表。
更新后需提交并推送到 main，客户端才会下载到新内容。客户端 `update-interval=86400` 只刷新本仓库发布内容，不会自动同步上游。
修改规则请编辑 sources.json，然后重新生成；不要直接修改生成的 list。
迁移时为空或被更早同一规则完全遮蔽的自定义列表不再引用，定义仍保留在 sources.json 中。
旧的 rules 根目录列表保留用于兼容其他配置；新配置只引用这里的分类文件。

## 主要策略调整

- Arc / Dia：`self-us.list` 将 `arc.net`、`diabrowser.com`、`diabrowser.ai`、`diabrowser.engineering` 及所有子域名交给 `🇺🇸 美国节点`。这是已知域名覆盖，不是厂商提供的完整第三方依赖清单。Dia 域名参考 [v2fly](https://github.com/v2fly/domain-list-community/blob/master/data/category-ai-!cn) 和 [OverseasAI](https://github.com/viewer12/OverseasAI.list/blob/main/rule/Surge/OverseasAI/OverseasAI.list)。

- Google 搜索、账号、API、reCAPTCHA、统计和推送等默认代理；Gemini 继续使用 AI 策略。
- 仅将 `dl.google.com`、`tools.google.com`、`crl.pki.goog`、`ocsp.pki.goog` 精确域名作为 Google 直连例外，不放行整个 google.com、googleapis.com 或 pki.goog。
- Google 下载/证书例外先于 Google 主列表；本机 HTTPS 观察只能证明当前路径可达，不能证明每台 Surge 设备、每个运营商都可直连。验证码选择代理是为了与 Google 登录流量保持一致出口。
- 用 blackmatrix7 当前 Telegram 列表替换原 Coldvvater 列表，并拆开 IP 与 ASN。
- SteamCN 采用当前上游，保留原有 steamstatic.com 和 test.steampowered.com 直连覆盖；独立状态站 steamstat.us 不再作为中国下载 CDN。
- 移除 Claude 的 datadog/sift 关键词和 sentry.io 等共享平台整域 AI 绑定，保留第一方域名及精确依赖。
- OpenAI 移除共享平台整域绑定、两个旧 IP 和 Vultr 整网 AS20473；补充官方网络建议中的域名及精确认证/支付/错误上报端点。语音 IP 改用 OpenAI 官方动态 JSON。
- Claude、OpenAI、Gemini 额外合并 v2fly 当前主分支分类，补齐 AI Studio、NotebookLM、Jules、Antigravity 及新增 Claude 域名，避免旧的生成列表遗漏新服务。
- 原 `GEOIP,CLOUDFLARE` 改为 `IP-ASN,13335`。GEOIP 使用国家代码，Cloudflare 网络应由 ASN 匹配。
- PikPak 下载逻辑保留优先直连；账号及主服务使用台湾策略，修正原逻辑中多余的 pikpak 关键词限制。
- 完全重复项按首次命中去重，保留原先优先命中的策略；Unblocking 中误写在 DOMAIN-SUFFIX 的通配符转换为 DOMAIN-WILDCARD。

## 参考与许可

- [Surge 规则顺序与 DNS](https://manual.nssurge.com/rules/overview.html)
- [Surge Rule Sets](https://manual.nssurge.com/rules/ruleset.html)
- [Google 原直连列表](https://github.com/ACL4SSR/ACL4SSR/blob/master/Clash/GoogleCN.list)（改用人工审核的四个精确例外）
- [blackmatrix7](https://github.com/blackmatrix7/ios_rule_script)（衍生规则遵循上游 GPL-2.0，原许可证见 licenses/blackmatrix7.txt）
- [GetSomeFries](https://github.com/VirgilClyne/GetSomeFries)（ASN 中国集合遵循上游 GPL-3.0，原许可证见 licenses/GetSomeFries.txt）
- [ACL4SSR](https://github.com/ACL4SSR/ACL4SSR)（LocalAreaNetwork 源）
- [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（AI 域名补全，MIT 原许可证见 licenses/v2fly.txt）
- [chenyk1219/surge](https://github.com/chenyk1219/surge)（Unblocking 源）
- [OpenAI 官方网络建议](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps)
- [OpenAI 语音 IP](https://openai.com/chatgpt-voice.json)
- [Vultr AS20473](https://docs.vultr.com/products/network/bgp/asn-information/as20473)

本地自定义列表与各上游源分别保留来源信息；引用上游内容的部分遵循各自的许可条件。
