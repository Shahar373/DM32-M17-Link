# Request 006 (to S7, and S3 for the firmware)

1. **S3:** GET_INFO reports no version or commit, so "the radio runs version X" rests on the read-back alone. Please
   report the build commit.
2. **S7:** C7's "boot confirmed" needs GET_INFO. A radio whose firmware has no host interface must be declared by
   `get_info: false` in the manifest; please add the field (and `expected_info`) to the manifest description.
3. **S7:** a job that stops before the lease is taken reports `gateway: unknown` in managed mode. C7 names no value for
   "never asked"; confirm or name one.
