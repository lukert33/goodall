# Setting up the domain

For the owner, once the domain is bought. `example.org` stands for the
domain; replace it. No credential goes in this repository: the registrar
login, its two-factor codes and any DNS API token live in 1Password, and
this file mentions them by name only.

## Before you start

- Buy the domain at a registrar where you hold the account. Turn on
  two-factor sign-in and registrar lock. Turn on auto-renew, and use a
  payment card that will not expire in the next two years.
- Turn on WHOIS privacy if the registrar offers it free, so your address
  and phone are not public.
- Save the registrar login in 1Password. Do not paste it anywhere else.

## 1. Turn on GitHub Pages

In the `lukert33/goodall` repository: Settings, Pages, Source "GitHub
Actions". The publishing workflow is in `hosting.md` and needs the
foundations seat's review before it is added.

## 2. DNS records

At the registrar's DNS page (leave its nameservers as they are), add:

| Type | Host | Value |
|---|---|---|
| A | `@` | `185.199.108.153` |
| A | `@` | `185.199.109.153` |
| A | `@` | `185.199.110.153` |
| A | `@` | `185.199.111.153` |
| AAAA | `@` | `2606:50c0:8000::153` |
| AAAA | `@` | `2606:50c0:8001::153` |
| AAAA | `@` | `2606:50c0:8002::153` |
| AAAA | `@` | `2606:50c0:8003::153` |
| CNAME | `www` | `lukert33.github.io` |

These are the addresses GitHub's documentation listed when this was
written, from memory and not rechecked on the day: confirm them against
"Managing a custom domain for your GitHub Pages site" before entering them.

## 3. Tell GitHub the domain

Settings, Pages, Custom domain: enter `example.org`, save, and wait for the
DNS check to pass. When it does, tick "Enforce HTTPS" (the certificate can
take up to an hour). With the Actions source, GitHub needs no `CNAME` file
in `site/`; the setting is enough.

Before the first request, verify the domain in your GitHub account settings
(Pages, Add a domain, a TXT record). That stops anyone else from claiming
a subdomain of it if the Pages setting is ever removed.

## 4. Check it

- `dig +short example.org` returns the four addresses above.
- `curl -sI https://example.org` answers `200` and `www.example.org`
  redirects to it.

## 5. After it works

Tell the outreach seat the domain, so the README and the site's footer can
name it. Nothing in the repository mentions the domain until then.
