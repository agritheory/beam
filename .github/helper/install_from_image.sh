#!/bin/bash
set -euo pipefail

cd "$BENCH_ROOT"
python -m compileall -q -x '/(\.git|node_modules)/' "$GITHUB_WORKSPACE"
if grep -lr --exclude-dir=.git --exclude-dir=node_modules '^<<<<<<< ' "$GITHUB_WORKSPACE"; then
	echo "Found merge conflicts" >&2
	exit 1
fi

# cupsd runs in the service container; pycups builds against the local headers.
apt-get update
apt-get install -y --no-install-recommends cups-client libcups2-dev iputils-ping

bench get-app beam "$GITHUB_WORKSPACE" --skip-assets
bench setup requirements --dev
bench pip install 'git+https://github.com/agritheory/test_utils.git@v1.30.1'
bench --site test_site set-config allow_tests 1 --parse
bench --site test_site set-config developer_mode 1 --parse
bench --site test_site set-config throttle_user_limit 100 --parse
bench --site test_site set-config host_name http://test_site:8000
bench --site test_site set-config auto_email_id test@example.com
bench --site test_site set-config mail_server smtp.example.com
bench --site test_site set-config mail_login test@example.com
bench --site test_site set-config mail_password test
bench --site test_site install-app beam
bench --site test_site list-apps
bench --site test_site execute beam.tests.setup.before_test
