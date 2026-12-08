# One command each. Optional: AWS_REGION (default us-west-2), NAME (default token-exchange-poc).
.PHONY: deploy test destroy check show-tokens

deploy:   ## Create everything and print the chat UI address
	./scripts/deploy.sh

test:     ## Smoke test: allowed and denied cases, plus the chat UI
	./scripts/test.sh

destroy:  ## Remove everything, then list anything left (non-zero exit if so)
	./scripts/destroy.sh

show-tokens: ## Print the decoded, scrubbed claims of each token in the flow
	./scripts/show_tokens.sh

check:    ## Offline checks: unit test, terraform validate, diagrams, secret scan
	./scripts/check.sh
