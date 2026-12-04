.PHONY: check test run backup

check:
	python scripts/check.py

test:
	python tests/test_unit_domain.py
	python tests/test_characterization.py

run:
	python server.py

backup:
	python scripts/backup_restore.py backup
