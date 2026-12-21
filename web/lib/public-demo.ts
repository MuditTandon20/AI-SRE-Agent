// Read at request time so one build serves both private and public deployments.
export function publicDemo() {
  return process.env.PUBLIC_DEMO === "true";
}
// Invited developers sign in to private workspaces; everyone else sees the public demo.
export function hostedWorkspaces() {
  return publicDemo() && process.env.HOSTED_WORKSPACES === "true";
}
