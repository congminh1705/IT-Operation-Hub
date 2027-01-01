export const assetLabels: Record<string, string> = {
  "In Stock": "Trong kho",
  "In Use": "Đang sử dụng",
  "Under Repair": "Đang sửa chữa",
  Retired: "Ngừng sử dụng",
};
const types: Record<string, string> = {
  LAPTOP: "Máy tính xách tay",
  DESKTOP: "Máy tính để bàn",
  MONITOR: "Màn hình",
  PRINTER: "Máy in",
  "NETWORK-DEVICE": "Thiết bị mạng",
};
export function assetTypeLabel(value: string) {
  return Object.hasOwn(types, value) ? types[value] : value;
}
