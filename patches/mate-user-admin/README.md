# mate-user-admin fix

`0001-password-strength-is-advice.patch` makes the password strength check in
the Users app (Control Center > Users) advice instead of a restriction
(#669). Upstream 1.7.0 enables the Confirm field only when libpwquality has no
complaint, so a password with a dictionary word ("Try to avoid common words")
could not be set at all. Spaced has no password restrictions: the strength
bar and the hint stay, in gray, and any password can be confirmed in the
new-user and change-password dialogs.

Spaced rebuilds Devuan's `mate-user-admin` 1.7.0-2 with this patch as
`1.7.0-2+spaced27.1` (`scripts/iso/build-mate-user-admin.sh`, in the marco
chroot).

Upstream: MATE may prefer to keep a strength requirement; a version that
makes it an option is the right submission (not sent yet).
