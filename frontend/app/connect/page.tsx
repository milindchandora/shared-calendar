import { redirect } from "next/navigation";
import { auth } from "@/auth";
import ConnectClaude from "@/components/ConnectClaude";

export default async function ConnectPage() {
  const session = await auth();
  if (!session?.backendToken || !session.appUser) redirect("/");
  return <ConnectClaude token={session.backendToken} me={session.appUser} />;
}
