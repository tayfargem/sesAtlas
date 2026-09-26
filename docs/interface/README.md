# Interface

Everything the outside world can reach: the JSON API, the browser screens, the rules the
browser UI must obey, and the scope that has actually been delivered.

| Document | Covers |
|---|---|
| [ui-standard.md](ui-standard.md) | **Binding.** The stack, ten hard rules, engine/app layering boundaries, deliberate absences, known capability limits, open decisions |
| [api-and-ui.md](api-and-ui.md) | Background jobs, web screens, endpoint reference, live telephony stream, settings endpoints, external JSON contract, error mapping, security boundary |
| [ui-scope.md](ui-scope.md) | Delivered operator/admin surface, shared behaviour, compatibility redirects, explicit non-goals |

Read [ui-standard.md](ui-standard.md) **before** changing any template, static asset or
browser behaviour. Its rules are enforced by tests, not by convention.

Configuration keys and profile layout are documented in
[../architecture/configuration.md](../architecture/configuration.md).
