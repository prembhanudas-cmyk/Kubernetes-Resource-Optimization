# Docker build failed with a gpg credentials error
- Symptom: `make docker-test` stopped with "error getting credentials ... gpg: public key decryption failed: Operation cancelled".
- Root cause: ~/.docker/config.json told Docker to use a password-store credential helper (credsStore) that needed a GPG key unlock, which could not happen inside the script.
- Fix: backed up the file and removed the credsStore/credHelpers entries; public images need no login, and the build then succeeded.

# Monitoring deployment timed out
- Symptom: `make monitoring` failed with "timed out waiting for the condition" while waiting for Prometheus.
- Root cause: on a slow internet connection the Prometheus, Grafana and kube-state-metrics images took longer than the 5-minute rollout timeout to download (pods stayed in ContainerCreating).
- Fix: waited until `kubectl -n monitoring get pods` showed all pods Running and re-ran the idempotent script; the rollout timeout was raised to 20 minutes.

# Docker CLI context warning
- Symptom: minikube printed "Unable to resolve the current Docker CLI context 'default'".
- Root cause: a stale Docker context entry left by another Docker installation.
- Fix: `docker context use default`; the warning was harmless and did not affect builds.

# Load test reported thousands of failed requests
- Symptom: the first optimisation report showed 60-95% failed requests (and 22,834,943 failures for 1 replica).
- Root cause: ab counted responses with different body lengths as failures; the 1-replica run also hit an ab exception-counter loop. No non-2xx responses were returned.
- Fix: corrected the parser and re-parsed the raw output - real failures: 1 of 14,064 requests.
