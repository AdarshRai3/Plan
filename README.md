# Interview Prep Plan progress sync

The HTML file already keeps a local copy of task ticks in the browser. This small Python server adds Upstash Redis sync while keeping the Redis token out of the HTML.

## Start

1. Make sure `.env` contains the Upstash REST credentials:

   ```env
   UPSTASH_REDIS_REST_URL=https://<your-database>.upstash.io
   UPSTASH_REDIS_REST_TOKEN=<your-rest-token>
   ```

2. Install Python 3.9 or newer, then run `python server.py` from this folder.
3. Open [http://localhost:3000](http://localhost:3000). Keep the server running while you use the plan.

Ticks save to browser storage immediately and sync to Redis automatically. The **Sync now** button retries a sync. The JSON backup and restore controls are still available.

Opening the HTML directly as a `file://` URL only uses that browser's local storage. To sync from another device, the server needs to be hosted somewhere reachable by that device, with the same Upstash credentials configured as server environment variables.

For a hosting service, configure `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` as secret environment variables, set `HOST=0.0.0.0`, and let the service provide `PORT`. Deploy the Python server and HTML together; static-only hosting will not run the sync API.

## Restart

Press `Ctrl+C` in the terminal running the server, then run `python server.py` again from this folder.
