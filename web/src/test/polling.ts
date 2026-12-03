// The plan job is polled once a second (POLL_MS in api/queries.ts), on real timers. A wait
// for the next status allows two polls with a wide margin, so a loaded machine is not
// mistaken for a bug; a test with several such waits gets a timeout that covers them all.
export const NEXT_POLL_TIMEOUT_MS = 5_000;
export const POLLING_TEST_TIMEOUT_MS = 20_000;
