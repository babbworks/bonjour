#!/bin/sh
# Bonjour laptop witness: real loop against a running provider.
set -eu
: "${BONJOUR_PROVIDER_TOKEN:?set BONJOUR_PROVIDER_TOKEN}"
bonjour init
bonjour connect babb --provider-url "${BONJOUR_PROVIDER_URL:-http://127.0.0.1:8765}" --board babb-work
bonjour doctor
bonjour board init babb-work
bonjour questions capture "Witness question from Bonjour" --topic bonjour
bonjour logger capture "Witness logger note from Bonjour" --topic bonjour
bonjour registry verify
bonjour status
echo "witness ok"
