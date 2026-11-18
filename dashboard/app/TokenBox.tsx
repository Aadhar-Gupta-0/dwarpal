"use client";

import { useEffect, useState } from "react";
import { getToken, setToken } from "@/lib/api";

// The human operator types the approver token here. It stays in this tab's sessionStorage only.
export default function TokenBox() {
  const [value, setValue] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const t = getToken();
    setValue(t);
    setSaved(t.length > 0);
  }, []);

  function save() {
    setToken(value.trim());
    setSaved(value.trim().length > 0);
  }

  return (
    <form className="tokenbox" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <label htmlFor="approver-token">Approver token</label>
      <input id="approver-token" type="password" autoComplete="off" value={value} placeholder="DWARPAL_APPROVER_TOKEN"
             onChange={(e) => { setValue(e.target.value); setSaved(false); }} />
      <button className="btn ghost" type="submit">{saved ? "Saved" : "Use token"}</button>
    </form>
  );
}
