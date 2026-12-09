# One command each. Optional: AWS_REGION (default us-west-2), NAME (default idjag-poc).
# Run from the repository root:  make -C id-jag deploy
.PHONY: deploy test destroy check

deploy:   ## Create everything and print the issuer address
	./scripts/deploy.sh

test:     ## Smoke test: the full ID-JAG flow, then the refused cases
	./scripts/test.sh

destroy:  ## Remove everything, then list anything left (non-zero exit if so)
	./scripts/destroy.sh

check:    ## Offline checks: terraform validate, diagram, secret scan
	./scripts/check.sh
