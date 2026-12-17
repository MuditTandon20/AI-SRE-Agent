// Read at request time so one build serves both private and public deployments.
export function publicDemo() {
  return process.env.PUBLIC_DEMO === "true";
}
