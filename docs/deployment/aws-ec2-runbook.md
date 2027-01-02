# AWS EC2 deployment runbook

Validated 2026-12-29 for a restricted synthetic-data demo. Commands below are for a new host unless stated otherwise; do not rerun blindly on the live host. Configuration is manual, not IaC.

## 1. Provision and prepare

Use Mumbai, Ubuntu 24.04 amd64, t3a.medium, encrypted 30 GiB gp3, public subnet with internet gateway, Elastic IP, IMDSv2 required, termination protection. Initially allow SSH only from your IPv4 /32. Keep 443 closed until local authentication tests pass. Use an ED25519 SSH key; verify host fingerprint via AWS console. Patch host and reboot if required. Install Docker Engine and Compose from the official Ubuntu Docker repository (https://docs.docker.com/engine/install/ubuntu/); use sudo rather than granting docker group access. Verify `docker version`, `docker compose version`, `systemctl is-active docker`, `df -h /` and `free -h`.

## 2. Deploy application

On EC2 create `/opt/telemetry-pipeline` owned by the deployment user, mode 0750. Transfer `compose.prod.yml` and `.env.prod.example` from the reviewed release. Create `.env.prod` with `install -m 0600 .env.prod.example .env.prod`. Generate a unique database password with a secure generator and edit privately. Set all seven image variables to the reviewed GHCR `image@sha256:...` references from one successful main release. Do not use mutable tags or mix releases. Keep a protected release manifest with exact digests; historical digests are not included in this runbook.

```bash
cd /opt/telemetry-pipeline
sudo docker compose --env-file .env.prod -f compose.prod.yml config --quiet
sudo docker compose --env-file .env.prod -f compose.prod.yml pull
sudo docker compose --env-file .env.prod -f compose.prod.yml up -d --no-build --pull never
sudo docker compose --env-file .env.prod -f compose.prod.yml ps -a
curl -fsS http://127.0.0.1:8501/_stcore/health
```

Expect six running services, healthy DB/broker and two exited-zero initialization jobs. Inspect logs for failed migrations or topic setup. Verify fresh telemetry and dashboard via SSH tunnel if needed. Do not print resolved Compose config or environment secrets.

## 3. Configure DNS and ingress

Create DNS-only A record `telemetry` in `krishrajpal.dev` pointing to the Elastic IP. Verify from WSL with `dig +short A telemetry.krishrajpal.dev`; no AAAA is expected. Install Nginx, apache2-utils and Certbot from Ubuntu APT after reviewing `apt install --simulate`. The tested versions were Nginx 1.24.0 and Certbot 2.9.0; use supported security updates rather than freezing versions.

Back up `/etc/nginx/nginx.conf` and any existing site files. Apply the two changes in `infra/nginx/nginx.conf.patch` manually inside the http block (package defaults may differ). Copy websocket.conf to `/etc/nginx/conf.d/`. Create `/var/www/letsencrypt/.well-known/acme-challenge` root:root 0755. Disable the packaged default site. Initially configure an HTTP-only default server returning 444 and an HTTP-only telemetry site as follows:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name telemetry.krishrajpal.dev;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/letsencrypt;
        default_type text/plain;
        try_files $uri =404;
    }
    location / { return 404; }
}
```

Enable both sites using symlinks in sites-enabled; validate `sudo nginx -t` before `sudo systemctl reload nginx`. Open SG TCP80 IPv4 anywhere. Place a temporary test file in the challenge directory; verify public HTTP 200 and dashboard 404 from WSL, then remove the file. Never expose the plaintext dashboard.

## 4. Credentials and certificate

```bash
sudo install -d -o root -g www-data -m 0750 /etc/nginx/auth
sudo test ! -e /etc/nginx/auth/telemetry.htpasswd && sudo install -o root -g www-data -m 0640 /dev/null /etc/nginx/auth/telemetry.htpasswd
sudo htpasswd -B -C 10 /etc/nginx/auth/telemetry.htpasswd telemetry-viewer
sudo chown root:www-data /etc/nginx/auth/telemetry.htpasswd
sudo chmod 0640 /etc/nginx/auth/telemetry.htpasswd
sudo certbot certonly --webroot -w /var/www/letsencrypt --cert-name telemetry.krishrajpal.dev --key-type ecdsa -d telemetry.krishrajpal.dev
```

Choose a strong unique password interactively; never commit the hash or key. Register ACME with your email and review terms. Verify certificate with `sudo certbot certificates`.

## 5. Activate final configuration

Transfer the reviewed infra files to the host. From their parent repository directory on EC2 (or an equivalent temporary staging directory):

```bash
sudo install -m 0644 infra/nginx/limits.conf /etc/nginx/conf.d/limits.conf
sudo install -m 0644 infra/nginx/telemetry.conf /etc/nginx/sites-available/telemetry.krishrajpal.dev
sudo install -m 0644 infra/nginx/reject-default.conf /etc/nginx/sites-available/reject-default
sudo nginx -t && sudo systemctl reload nginx
```

Ensure sites-enabled links point to those two files only. Keep 443 blocked externally. Test locally:

```bash
curl -I --resolve telemetry.krishrajpal.dev:80:127.0.0.1 http://telemetry.krishrajpal.dev/
curl -I --resolve telemetry.krishrajpal.dev:443:127.0.0.1 https://telemetry.krishrajpal.dev/
curl --user telemetry-viewer --resolve telemetry.krishrajpal.dev:443:127.0.0.1 https://telemetry.krishrajpal.dev/_stcore/health
```

Expect 301, 401 and `ok` respectively. Do not use `-k`. Test wrong password (401), root (200 with credentials), unauthenticated health/config/stream (401), authenticated WebSocket upgrade (101), unknown SNI rejection. Then allow SG TCP443 IPv4 anywhere. From WSL repeat public redirect/auth tests without --resolve; check 80/443 reachable and 8501/8080/5432/9092 inaccessible. Verify browser navigation and chart updates. Keep SSH restricted.

## 6. Renewal

```bash
sudo install -o root -g root -m 0750 infra/certbot/reload-nginx.sh /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
sudo systemctl enable --now certbot.timer
systemctl is-enabled certbot.timer
systemctl is-active certbot.timer
sudo certbot renew --cert-name telemetry.krishrajpal.dev --dry-run --run-deploy-hooks
sudo journalctl -u nginx --since '10 minutes ago' --no-pager
sudo certbot certificates
```

Dry run uses staging and does not replace the live certificate. Nginx validation messages on stderr are normal if successful; verify reload journal and unchanged production certificate. Recheck HTTPS 401. Initial expiry 2027-03-29; monitor future expiry and renewal failures.

## 7. Operations and troubleshooting

| Symptom | Checks |
|---|---|
| DNS wrong | dig A, Cloudflare record, EIP association |
| Timeout | SG, route table, listener (`ss -lntp`), NACL |
| TLS error | certificate dates, hostname, nginx -t, error log |
| 401 | correct username/password, password file permissions |
| 502 | loopback health, Compose ps and dashboard logs |
| WebSocket failure | upgrade map, proxy headers, browser developer tools |
| Renewal failure | public HTTP challenge path, certbot logs, timer journal |
| Stale data | consumer/broker/DB logs, latest telemetry timestamp |

Daily initially: `df -h /`, `free -h`, `sudo docker stats --no-stream`, `sudo docker system df`, AWS CPU credits and billing. Inspect `/var/log/nginx/telemetry.error.log` and access log. Docker json-file rotation 10m/3 files per service; host Nginx daily logrotate with 14 rotations, not a strict size cap. Review capacity within 24 hours.

## 8. Rollback and containment

If ingress fails, close public 443 first; restore the backed-up HTTP challenge-only configuration and default rejection site, validate and reload. Do not restore a plaintext dashboard. For application rollback, restore prior reviewed digest references and recreate affected services after verifying schema compatibility; migrations may require separate recovery planning. Do not automatically downgrade or delete volumes. No tested backup/restore yet. Stop simulator if disk exhaustion threatens; investigate before deleting data. For compromise, restrict ingress, rotate credentials and investigate.

## 9. Database security provisioning and migration

Task 014b introduces dedicated database credentials and application permissions.

### Fresh deployment

1. Configure administrator credentials and generate independent migration, consumer and dashboard passwords.
2. Restrict `.env.prod` to mode 0600.
3. Obtain the reviewed Compose configuration, provisioning scripts, security SQL files and digest-pinned container images from the same release.
4. Validate Compose configuration and pull the required images.
5. Run `scripts/provision_database.sh` with the production Compose arguments and exported service passwords.
6. Start the application services after provisioning succeeds.

### Existing deployment

Perform the transition during a controlled maintenance window.

- Keep Nginx Basic Authentication enabled.
- Record existing container image digests, database revision, application table ownership and retention job configuration.
- Back up the current environment, Compose configuration and PostgreSQL authentication configuration.
- Create a database recovery point and verify that sufficient disk capacity is available.
- Stop the simulator, consumer and dashboard before changing credentials or ownership.
- Run administrative provisioning and upgrade the database to Alembic head.
- Verify authentication, application permissions, ownership and retention jobs.
- Recreate application containers with their restricted credentials and reviewed image digests.
- Verify ingestion freshness, consumer logs, dashboard health, failure metadata presentation and external access restrictions.

Do not delete persistent volumes.

### Verification

Run the automated database authentication and authorization checks against the deployed database.

Verify that application containers no longer receive administrator credentials and that the simulator receives no database credentials.

Confirm that both application retention jobs remain scheduled and owned by `pipeline_owner`.

### Rollback and containment

If provisioning or application verification fails, stop affected services and retain restricted ingress.

The provisioning script attempts to restore the preceding PostgreSQL authentication configuration if authentication installation fails.

Application image rollback alone does not reverse database ownership, permissions or authentication changes. Alembic downgrade of revision `0003` revokes application grants but does not restore the original administrator-owned database configuration.

Use a reviewed database recovery procedure or a compatible application rollback after evaluating the database state.

Do not perform destructive schema downgrades or volume deletion as a routine production rollback.

### Credential rotation

Generate new credentials for the affected service and update the protected environment file.

Stop affected application services, rerun administrative provisioning with the updated credentials, and recreate the services that consume those credentials.

Verify authentication and application health before completing rotation.

Administrator credential rotation is a separate administrative operation. Editing `POSTGRES_PASSWORD` in an environment file does not automatically change an existing PostgreSQL administrator password.

## Evidence and limitations

Production issuance, local WebSocket 101, public 301/401, authenticated browser charts, and staging renewal with successful reload at 18:20:05 UTC were observed. Final SG screenshot and sustained automatic refresh interval are not independently verified. Actual unattended renewal, capacity/load, reboot recovery and backup restoration remain untested. See [accepted risks](accepted-risks.md).

## Public dashboard hardening

See [ADR 009](../adr/009-public-dashboard-hardening.md)
for the application, container and ingress security controls.

### Deployment precautions

- Keep Basic Authentication enabled during deployment.
- Back up the current Compose configuration, image references
  and Nginx configuration before making changes.
- Record whether limits.conf existed before deployment.
- Install limits.conf in /etc/nginx/conf.d/ before installing
  the updated telemetry virtual host.
- Run nginx -t before reloading Nginx.
- Recreate only application containers affected by the release.
- Do not recreate the database or broker unnecessarily.

### Post-deployment verification

- Verify application containers remain non-root.
- Verify capability sets are zero and NoNewPrivs is enabled.
- Verify dashboard memory, CPU and PID limits.
- Verify Streamlit security configuration.
- Verify authenticated HTTPS and WebSocket functionality.
- Verify dashboard refresh, device charts and pagination.
- Verify telemetry ingestion and data freshness.
- Verify controlled HTTP rate limiting and recovery.
- Inspect container restarts, OOM state and resource consumption.

### Rollback

If application verification fails, restore the previous Compose
configuration and pinned image references, then recreate the
affected application containers.

If Nginx verification fails, restore the previous virtual host
and shared configuration files. Remove limits.conf only if it
was newly introduced by this deployment.

Validate the restored Nginx configuration with nginx -t before
reloading.

Do not remove Basic Authentication until all public launch
acceptance criteria have been satisfied and approval is given.
