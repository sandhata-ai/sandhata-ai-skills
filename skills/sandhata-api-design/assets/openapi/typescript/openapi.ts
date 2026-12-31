import { buildApp } from "./app.ts";

const app = await buildApp(false); // no log: only the contract goes to the output
await app.ready();
process.stdout.write(`${JSON.stringify(app.swagger(), null, 2)}\n`);
await app.close();
