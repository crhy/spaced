# wsdd2 fix (opt-in trial)

`soap-utf8.patch` lets wsdd2 answer WSD metadata requests whose Content-Type is
`application/soap+xml; charset=utf-8` (issue #641/#650). The packaged parser
needed an exact string match and answered those requests with HTTP 400; Python
wsdd accepts both forms. The patch accepts the bare SOAP type or a single UTF-8
charset parameter, ignoring case and allowing quoted UTF-8.

Since 1.27 wsdd2 is Spaced's only WSD responder (package `spaced-wsdd2`,
#650). `scripts/iso/build-wsdd2.sh` builds it from the pinned Devuan source in
the marco chroot; the measurements are in docs/benchmarks/1.27-wsd-trial.md.

Upstream: the project's listed home (github.com/Andy2244/wsdd2) no longer
exists, so the fix goes to Debian's wsdd2 package as a bug with this patch
(prepared 2026-12-30). Drop the patch when Debian/Devuan ship it.
