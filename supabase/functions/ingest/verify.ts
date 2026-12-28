// Who may write: the fund.yml workflow, on main, of this one repository. GitHub signs a token saying so for
// each run and it expires in minutes, so there is no password or key to store or leak.

const ISSUER = "https://token.actions.githubusercontent.com";
const REPOSITORY_ID = "1322134467"; // PatGuettler/robinhood-trade; ids are never reused, names can be
export const AUDIENCE = "robinhood-trade-supabase";

// deno-lint-ignore no-explicit-any
export async function verify(token: string, jwtVerify: any, keys: any): Promise<void> {
  const { payload: p } = await jwtVerify(token, keys, { issuer: ISSUER, audience: AUDIENCE, algorithms: ["RS256"] });
  const ok = p.repository_id === REPOSITORY_ID && p.ref === "refs/heads/main" &&
    /\/\.github\/workflows\/fund\.yml@refs\/heads\/main$/.test(String(p.workflow_ref)) &&
    ["schedule", "workflow_dispatch"].includes(String(p.event_name));
  if (!ok) throw new Error("token is not from the fund workflow on main");
}
