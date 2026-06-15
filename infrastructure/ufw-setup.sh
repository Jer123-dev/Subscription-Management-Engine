#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────────────────────
# Tweet2Moon — UFW Firewall Setup Script
# Locks down the server to only allow SSH (22), HTTP (80), and HTTPS (443).
# The internal Python webhook port (8080) and SQLite database are completely
# isolated from external access — only reachable via localhost (Nginx proxy).
#
# Usage:
#   chmod +x ufw-setup.sh
#   sudo ./ufw-setup.sh
#
# ⚠️ WARNING: This script will reset and enable UFW. Ensure you have
#    console access to the server in case SSH gets locked out.
# ──────────────────────────────────────────────────────────────────────────────

set -euo pipefail

echo "🔒 Tweet2Moon — Firewall Configuration"
echo "========================================"

# ─── 1. Reset UFW to clean slate ─────────────────────────────────────────────
echo ""
echo "🔄 Resetting UFW to defaults..."
ufw --force reset

# ─── 2. Set default policies ─────────────────────────────────────────────────
echo "📋 Setting default policies (deny incoming, allow outgoing)..."
ufw default deny incoming
ufw default allow outgoing

# ─── 3. Allow SSH (port 22) ──────────────────────────────────────────────────
# Critical: Without this rule, you'll lose remote access!
echo "🔑 Allowing SSH (port 22/tcp)..."
ufw allow 22/tcp comment 'SSH Access'

# ─── 4. Allow HTTP (port 80) ─────────────────────────────────────────────────
# Required for Let's Encrypt certificate challenges and HTTP → HTTPS redirect
echo "🌐 Allowing HTTP (port 80/tcp)..."
ufw allow 80/tcp comment 'HTTP - Certbot & Redirect'

# ─── 5. Allow HTTPS (port 443) ───────────────────────────────────────────────
# The only public-facing port for webhook ingestion via Nginx
echo "🔐 Allowing HTTPS (port 443/tcp)..."
ufw allow 443/tcp comment 'HTTPS - Webhook Ingestion'

# ─── 6. Explicitly deny internal Python port from external access ─────────────
# Port 8080 is the internal aiohttp webhook server.
# Nginx reverse-proxies to 127.0.0.1:8080 — no external access needed.
echo "🚫 Blocking external access to port 8080 (internal webhook server)..."
ufw deny 8080/tcp comment 'Block external access to Python webhook server'

# ─── 7. Enable UFW ──────────────────────────────────────────────────────────
echo ""
echo "🚀 Enabling UFW..."
ufw --force enable

# ─── 8. Display final status ─────────────────────────────────────────────────
echo ""
echo "✅ Firewall configured successfully!"
echo ""
ufw status verbose
echo ""
echo "──────────────────────────────────────────────"
echo "  SUMMARY"
echo "──────────────────────────────────────────────"
echo "  ✅ SSH    (22/tcp)   — ALLOWED"
echo "  ✅ HTTP   (80/tcp)   — ALLOWED (Certbot)"
echo "  ✅ HTTPS  (443/tcp)  — ALLOWED (Webhooks)"
echo "  🚫 8080   (tcp)      — DENIED  (Internal only)"
echo "  🚫 SQLite (file)     — NOT NETWORK-ACCESSIBLE"
echo "──────────────────────────────────────────────"
echo ""
echo "💡 Nginx reverse-proxies HTTPS → localhost:8080"
echo "   External clients can NEVER reach port 8080 directly."
