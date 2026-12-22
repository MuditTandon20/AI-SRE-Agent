import { Site } from "./site";
import { currentOffer } from "@/lib/offer";

// Who runs this deployment. Set on the server; shown exactly as written.
export function operator() {
  return {
    name: process.env.BUSINESS_NAME?.trim() || null,
    email: process.env.SUPPORT_EMAIL?.trim() || null,
    address: process.env.BUSINESS_ADDRESS?.trim() || null,
  };
}
export async function LegalPage({
  title,
  updated,
  children,
}: {
  title: string;
  updated: string;
  children: React.ReactNode;
}) {
  const { name, email, address } = operator();
  const { open_signup } = await currentOffer();
  return (
    <Site openSignup={open_signup}>
      <article className="prose">
        <h1>{title}</h1>
        <p className="muted">Last updated {updated}</p>
        {children}
        <h2>Contact</h2>
        {name || email || address ? (
          <p>
            {name && <>{name}. </>}
            {address && <>{address}. </>}
            {email && <a href={`mailto:${email}`}>{email}</a>}
          </p>
        ) : (
          <p>
            Contact details are not published yet. Paid plans stay closed until
            they are.
          </p>
        )}
      </article>
    </Site>
  );
}
