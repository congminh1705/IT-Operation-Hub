import Link from "next/link";

export default function NotFound() {
  return (
    <main className="missing-page">
      <section className="workspace-recovery">
        <strong>404</strong>
        <h1>Không tìm thấy trang</h1>
        <p>Kiểm tra lại đường dẫn hoặc quay về trang tổng quan.</p>
        <Link className="ui-button" href="/dashboard">
          Về tổng quan
        </Link>
      </section>
    </main>
  );
}
