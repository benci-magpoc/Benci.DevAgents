# Development baseline

This branch starts from the existing hosted integration branch. The private operator ledger, machine settings, historical evidence and local access state stay outside this published history. Retain the private recovery store. A clone alone does not establish assignment authority or proof of acceptance.

## Operator setup

Review each file under OperatorTemplates in a trusted private copy. Supply the absolute trusted procedure root's parent for @FOUNDATION@, the approved validation directory for @VALIDATION_ROOT@ and the approved archive directory for @ARCHIVE_ROOT@ as applicable. Use JSON escaping for JSON strings. Restore any required authorized legacy roots separately. Remove the .in suffix and install at the relative location below only after verifying path ownership and local policy. Do not commit machine settings or launch validation with placeholders.

- procedures/ValidationStorage.json

## Recovering the controller

The public controller accepts reviewed queue candidates for this repository only. One-time migration identities and other repository permissions are excluded. A trusted operator must supply independent local configuration for any additional approved repositories. Restore the signed-off private preservation manifest, installed pins, current.json, worker bindings, and the original shared database before resuming real work. Never substitute a blank registry. The historical manifest is digest checked by the validator. Preserve that check.

Test the controller independently with Python 3.12+ using python -I -B tests/test_gwf_merge.py <absolute-existing-test-directory>. These isolated cases do not need production credentials, contact GitHub or use the real queue.

For eligible merges the designated writer holds the managed destination reservation. Compare both tips and combined tree, enforce host permissions and checks, send the expected source SHA once and reconcile the actual remote parents, tree, files and destination before release. A destination writer outside the coordinator can still race the request. Stop for reconciliation on an uncertain result. This procedure supersedes older guidance requiring a host guard on both tips. Technical review never provides GitHub approval.

The default peer list includes only this repository. Pass a trusted -Peer array of name=absolute-path entries for any required private peer checkouts. Keep local paths outside shared history.
