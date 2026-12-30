# wsdd2 fix (opt-in trial)

`soap-utf8.patch` lets wsdd2 answer WSD metadata requests whose Content-Type is
`application/soap+xml; charset=utf-8` (issue #641/#650). The packaged parser
needed an exact string match and answered those requests with HTTP 400; Python
wsdd accepts both forms. The patch accepts the bare SOAP type or a single UTF-8
charset parameter, ignoring case and allowing quoted UTF-8.

wsdd2 is not in the image yet. `scripts/iso/build-wsdd2.sh` builds it from the
pinned Devuan source for the opt-in trial described in
docs/benchmarks/1.27-wsd-trial.md; Python wsdd stays the default.

Upstream: not sent yet.
