/** Words for Settings › Accounts & limits that read a server answer. */

/** The second ask when the server refuses to remove an account that sessions
 * still run on: "Personal is still used by usage-report". The server's own
 * text (`still in use by 'a', 'b' and 3 more — swap it off it first …`) is
 * read for the names only. */
export function accountInUseTitle(label: string, serverMsg: string): string {
  const m = /still in use by (.*?) — /.exec(serverMsg || "");
  const who = m ? m[1].replace(/'([^']*)'/g, "$1").trim() : "";
  return label + " is still used by " + (who || "some sessions");
}
