# 10 · Fly.io ToS check (draft by echo; English version by Lynx, 2026-12-26)

- Page read: https://fly.io/legal/terms-of-service/ | Read: 2026-12-25 21:5x Beijing
- Page states: Effective date: April 29th, 2026

## Clauses that map to our agent

| Clause | Original point | Our side |
|---|---|---|
| §1 Restrictions (a)(c) | must not interfere with or disrupt the integrity or performance of Fly.io services | normal Sprite + connector calls only; no load testing, no request flooding |
| §1 Restrictions (b)(e) | must not decompile, copy, or build derivative works from the service | nothing is built on Fly.io's own service as source material |
| §1 Restrictions (d) | must not sublicense or use for third-party benefit | we compete ourselves; no sublicensing |
| §1 Restrictions (f) | must not use beyond the scope permitted by the agreement | free plan = 1 Sprite, used normally |
| §4.1 Customer Warranty | customer data must not infringe, be unlawful, or carry malicious code | images are self-generated; the curly-brace JSON comes from our own code |
| §4.2 Data and Security | customer is responsible for passwords / access credentials | connectors hold the keys; no key inside the Sprite |
| §4.3 DMCA | infringement reports go to abuse@fly.io | no third-party copyrighted material used |

## Conclusion

Checked clause by clause: **no conflicts**. The one point to watch is §4.1(d)/§1(a) — no scraping abuse against third-party sites (the watch sites); only use their public interfaces in normal fashion.

## Appendix: verbatim excerpt (§1 Restrictions)

> Restrictions. Customer will not, and will not permit any Authorized User or other party to: (a) knowingly interfere with or disrupt the integrity or performance of the Fly.io Services ... (c) interfere in any manner with the operation of the Fly.io Services or the hardware and network used to operate them; (d) sublicense ... (e) modify, copy or make derivative works based on any part of the Fly.io Services; or (f) otherwise use the Fly.io Services in any manner that exceeds the scope of use permitted under this Agreement.
