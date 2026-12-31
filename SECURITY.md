# Security & responsible use

Onyx is created by NeoZ as a coding agent and an **ethical, authorised**
security assistant. This document states what it is for, what it refuses, and
how to report a problem.

## Intended use

- Building, editing and debugging software you own or are authorised to work on.
- **Authorised** security work: scanning your own code for vulnerabilities and
  secrets, auditing your dependencies, and performing benign reconnaissance
  (HTTP headers, TLS facts, DNS, bounded port checks) against targets you have
  explicit permission to test.

## The scope model

All network reconnaissance is gated by an authorised **scope** that fails
closed:

- With **no** scope declared, Onyx offers **no** network recon at all — only
  local, read-only static analysis.
- With a scope declared, every recon call re-checks the target and **refuses**
  anything that is not in scope (and anything on the explicit deny list).
- Scope forms: exact hosts (and their subdomains), `*.wildcard` domains, single
  IPs, and CIDR ranges.

Declare scope in `onyx.toml` (`[security]`) or a `scope.txt` file. Only list
systems you are **authorised, in writing,** to test.

## What Onyx deliberately does NOT do

Onyx does not ship, and its agent is instructed not to help with:

- exploitation frameworks, shellcode, or weaponised payloads;
- credential attacks (brute force, spraying, cracking);
- phishing, social engineering, or fake-identity / sybil generation;
- detection / AV / EDR evasion;
- mass or unscoped scanning or targeting;
- OSINT dossiers on private individuals.

These exclusions are by design and are not configurable.

## Reporting a vulnerability in Onyx

If you find a security issue **in Onyx itself**, please open a private report
via the repository's security advisories, or an issue that does not disclose
exploit details, at <https://github.com/isneoz1/Onyx>. We aim to respond
promptly.

## Your responsibility

You are responsible for how you use Onyx and for complying with all applicable
laws and engagement rules. Testing systems without authorisation is illegal in
most jurisdictions.
