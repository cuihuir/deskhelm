# ADR 0053. Attach a local file to an operator prompt

Web and Android operators may explicitly send one file with a prompt to a
managed host advertising `prompt_attachment`. Picking a file has no effect
on the host. Send carries the bytes and basename in the authenticated HTTPS
or loopback control request with the ordinary command ID. The workstation
stages the file privately outside the project. The Bridge routes an opaque
reference bound to the issuer, target and command ID. Its existing 1 MiB
wire bound, receipts and permission checks still apply.

Only the selected host resolves the reference for delivery to its vendor.
Drivers prefer native image input where available and otherwise pass an
explicit file reference to the vendor, under the vendor's existing tool
permissions. Operator echoes identify the attachment by name. An upload
reference never authorizes a download or a new model turn. [ADR 0065](0065-session-images.md)
adds separate, short-lived snapshots for session images. Native conversations
can outlive these temporary files.

The upload limit is 8 MiB per command. All surfaces sharing the runtime
directory share a 128 MiB / 64-file quota. A later upload reclaims entries
older than 24 hours. A fresh, full store refuses new files rather than
evicting a file that may still be in use. Opening and replaying a transcript
never resubmits a file.
