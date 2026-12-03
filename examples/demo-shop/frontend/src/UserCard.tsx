import { useEffect, useState } from "react";
import { fetchUser, User } from "./api";

export function UserCard({ id }: { id: number }) {
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    fetchUser(id).then(setUser);
  }, [id]);

  if (!user) return <p>Loading…</p>;
  return (
    <div className="card">
      <h2>{user.full_name}</h2>
      <a href={`mailto:${user.email}`}>{user.email}</a>
    </div>
  );
}
