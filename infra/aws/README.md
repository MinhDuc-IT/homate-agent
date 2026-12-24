# Hạ tầng AWS cho HomeMate

Thông tin URL, kết quả kiểm tra và lệnh stop/start của bản demo hiện tại:
[Vận hành bản demo AWS](../../docs/aws-demo.md).

Terraform tạo một hub cloud, cùng kiến trúc Compose với local. Chỉ chạy
`apply` sau khi đã xem plan và dự toán. Module không tự deploy ứng dụng hoặc
đưa API key/PIN vào Terraform.

## Tài nguyên mặc định

| Thành phần | Cấu hình |
| --- | --- |
| Region | Sydney `ap-southeast-2` |
| EC2 | Ubuntu 24.04 LTS chính thức của Canonical, amd64; `m7i-flex.large` (2 vCPU/8 GiB) |
| Ổ hệ điều hành | 20 GiB gp3, mã hóa; xóa khi terminate EC2 |
| Ổ dữ liệu | 80 GiB gp3, mã hóa; độc lập với EC2 và có `prevent_destroy` |
| Mạng | VPC và một public subnet riêng, Internet Gateway; không có NAT Gateway |
| IP | Một Elastic IP cho DNS A record ổn định |
| Firewall | TCP 80/443 public; SSH đóng mặc định |
| Quản trị | SSM Session Manager; SSH tùy chọn chỉ từ CIDR được cấu hình |
| ECR | Sáu repository `homate/<service>`; tag immutable, scan khi push |
| IAM của EC2 | SSM và quyền pull sáu repository; không có quyền push/quản trị AWS |
| Budget | Tùy chọn email cảnh báo 80% và 100% ngân sách tháng của **toàn tài khoản** |

2 vCPU/8 GiB là cấu hình thử nghiệm bằng credit Free Plan, chưa được chứng minh
đủ cho toàn bộ STT/TTS/KWS và embedding chạy đồng thời. Build image trên máy cá nhân,
EC2 chỉ pull và chạy; đo RAM/độ trễ trước khi chốt. Tổng lưu trữ mặc định là
**100 GiB: 20 GiB hệ điều hành + 80 GiB dữ liệu**.
Budget mặc định 50 USD chỉ là ngưỡng cảnh báo khi bật email, không phải dự toán
hoặc giới hạn chi tiêu. Module không tạo DNS record, không mua domain, không
tạo GPU/RDS/IoT/load balancer.

## Trạng thái và điều kiện chạy

Cần Terraform >= 1.11, AWS CLI và danh tính AWS có quyền tạo các tài nguyên trên.
Thêm quyền AWS Budgets nếu bật cảnh báo. Dùng AWS SSO/profile hoặc cơ chế đăng
nhập đang có; không thêm access key vào `.tf`/`.tfvars`. Provider AWS được khóa
bằng `.terraform.lock.hcl`; commit file lock cùng module.

Backend mặc định là **local state**. Giữ state và backup ở nơi riêng tư, không
đưa vào Git, không xóa để "làm lại" hạ tầng đã tạo. Không chạy đồng thời từ hai
máy/state khác nhau. Module chưa tự tạo backend S3; có thể chuyển backend sau.

Từ thư mục repository:

```powershell
Copy-Item infra/aws/terraform.tfvars.example infra/aws/terraform.tfvars
# Sửa aws_account_id thành tài khoản thật, cùng các lựa chọn cần thiết.
terraform -chdir=infra/aws init
terraform -chdir=infra/aws fmt -check -recursive
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

`terraform test` dùng mock provider: không cần credential và không gọi AWS.
Để xem plan thật, đăng nhập AWS bằng phương thức của bạn rồi kiểm tra tài khoản:

```powershell
$env:AWS_PROFILE = "homate"
aws sts get-caller-identity --profile homate
terraform -chdir=infra/aws plan "-out=review.tfplan"
terraform -chdir=infra/aws show review.tfplan
```

Profile `homate` dùng phiên đăng nhập qua trình duyệt (`aws login --profile homate
--region ap-southeast-2`). Không xuất access key vào shell hoặc ghi vào tfvars.
Với AWS new experience, giữ tài nguyên trong region của project; cấu hình này
đã chọn Sydney. Plan cần quyền đọc AWS, nhưng plan thành công chưa xác nhận quyền
tạo mọi tài nguyên; lỗi quota/quyền tạo vẫn có thể xuất hiện khi apply.

Free Tier eligible không có nghĩa máy chạy miễn phí vô hạn. Giá niêm yết đọc từ
AWS ngày 23/12/2026: `m7i-flex.large` Linux ở Sydney 0,1197 USD/giờ; gp3
0,096 USD/GB-tháng; public IPv4 0,005 USD/giờ. Với 730 giờ và 100 GB gp3,
tổng cơ bản khoảng **100,63 USD/tháng**, chưa gồm ECR, truyền dữ liệu, thuế và
API AI bên ngoài AWS, chưa trừ ưu đãi khác. Credit có thể hết trước thời hạn
Free Plan. Dừng EC2 khi không test vẫn giữ phí lưu trữ và IPv4; kiểm tra giá
hiện hành trước khi apply. Chưa bật budget nếu chưa cung cấp email nhận cảnh báo.

Kiểm tra region/account, số EC2, dung lượng ổ và quyền mạng. Đối chiếu giá EC2,
EBS, ECR, public IPv4 và lưu lượng tại region đã chọn bằng AWS Pricing Calculator;
LLM/Gemini được tính phí riêng theo provider. Có thể bật `budget_email` để nhận
cảnh báo; cảnh báo có độ trễ và không tự stop máy.

Sau khi quyết định tạo tài nguyên, áp dụng đúng plan đã xem:

```powershell
terraform -chdir=infra/aws apply review.tfplan
terraform -chdir=infra/aws output
```

Một `project_name` tương ứng một namespace ECR trong region. Đổi `environment`
không đủ để chạy hai module độc lập cùng `project_name`: repository ECR sẽ trùng
tên. Dùng `project_name` khác hoặc thiết kế chia sẻ registry trước khi mở rộng.

## Script khởi tạo máy chủ

Terraform chỉ gửi script và ID volume trong user data; không có secret ứng dụng.
Script sẽ:

1. Chờ đúng volume theo NVMe serial của EBS, không đoán `/dev/nvme1n1`.
2. Chỉ format khi đúng volume và chưa có filesystem/partition/signature. Với
   ext4 có sẵn thì mount lại; filesystem khác sẽ bị từ chối.
3. Mount tại `/srv/homate`, bind `/var/lib/docker` và `/var/lib/containerd` vào
   volume. Cả volume Compose và image store mới của Docker nằm trên ổ dữ liệu.
4. Tạo `/opt/homate` trỏ tới `/srv/homate/project`; checkout và `.env.production`
   trong đây sống qua việc thay ổ hệ điều hành/EC2.
5. Cài Docker Engine/Compose từ repository Docker chính thức, Python, Git và
   AWS CLI; bật SSM agent của Ubuntu AWS image.

Systemd chặn Docker/containerd nếu mount không sẵn sàng, thay vì ghi nhầm vào
ổ hệ điều hành. Chờ `cloud-init status --wait` trên máy: Terraform báo apply
xong **không đồng nghĩa cloud-init đã xong**. Kiểm tra:

```bash
sudo cloud-init status --wait
sudo test -f /srv/homate/bootstrap-ready
sudo systemctl status homate-data docker containerd --no-pager
findmnt /srv/homate
findmnt /var/lib/docker
findmnt /var/lib/containerd
sudo docker compose version
```

Nếu bootstrap lỗi, xem `/var/log/cloud-init-output.log` và
`journalctl -u homate-data`. Không tự format thủ công khi chưa xác minh volume.
Cloud-init có thể chờ tối đa 15 phút để Terraform gắn volume. Chỉ định cùng
Nitro/x86_64 khi đổi loại máy; ARM hoặc Xen bị chặn trước khi tạo EC2.

## Đăng nhập quản trị

Dùng Session Manager trên AWS Console hoặc lệnh trong output `ssm_command`.
AWS CLI `start-session` cần cài thêm Session Manager plugin trên máy cá nhân.
Với profile `homate`, mở terminal bằng:

```powershell
aws ssm start-session --profile homate --region ap-southeast-2 --target INSTANCE_ID
```

Thay `INSTANCE_ID` bằng output `instance_id`, sau đó dùng `sudo -i` trên host
để chạy công cụ triển khai. AWS CLI trên host được cài bằng trình cài v2 chính
thức; không dùng gói apt `awscli` trên Ubuntu 24.04.

`Session Manager` và `Run Command` là hai chức năng khác nhau. Khi chẩn đoán
project hiện tại, terminal Session Manager đã chạy được, nhưng Run Command trả
`AccessDenied` ở invocation dù `SendCommand` trả command ID. Chưa xác định được
policy/ngữ cảnh cụ thể gây từ chối. Kiểm tra lại quyền với `aws:RequestedRegion`
đúng region trước khi kết luận thiếu quyền; mô phỏng IAM không chứng minh được
mọi ngữ cảnh thực thi bất đồng bộ. Có thể deploy qua terminal Session Manager
đã xác minh mà không cấp thêm quyền IAM hoặc mở SSH. Không coi SSM `Online`
là bằng chứng Run Command đã hoạt động.

Không cần mở cổng 22 để dùng SSM. Instance phải có Internet qua EIP/route để
agent kết nối; nếu SSM chưa online, kiểm tra EC2 console log/cloud-init.
Danh tính quản trị cần quyền SSM StartSession riêng; policy trên role EC2 chỉ
cho agent hoạt động, không cấp quyền đăng nhập cho người dùng AWS.

Nếu muốn SSH/SCP, dùng key pair đã tồn tại trong **cùng region**, đặt cả
`ssh_key_name` và `admin_ssh_cidrs = ["<IP public của bạn>/32"]` rồi xem plan.
Module không tạo hoặc lưu private key. Không dùng `0.0.0.0/0` cho SSH.

## Build và deploy ứng dụng

Trên máy build, lấy `registry_host` và `image_registry` từ output. Điền
`IMAGE_REGISTRY` vào `.env.production`, `IMAGE_TAG` là Git SHA mới. Đăng nhập
ECR bằng **danh tính của người build có quyền push**, không dùng role EC2:

```powershell
$region = terraform -chdir=infra/aws output -raw aws_region
$registryHost = terraform -chdir=infra/aws output -raw registry_host
aws ecr get-login-password --region $region | docker login --username AWS --password-stdin $registryHost
python tools/cloud.py check
python tools/cloud.py build
python tools/cloud.py push
```

Tag immutable: không push đè cùng Git SHA. Khi cần rebuild cùng code với base
image mới, dùng tag phiên bản mới. Lifecycle chỉ dọn image **untagged** sau 7
ngày; không tự xóa release đang chạy. Không cần build Unity/AI model trên EC2.

Trên host, clone/copy checkout đúng Git SHA vào `/opt/homate`. Với repository
private, cấu hình truy cập Git riêng; không đưa Git token vào user data.
Tạo `.env.production` riêng trên host và đặt quyền `chmod 600`; không copy file
state/tfvars lên EC2. Chạy công cụ deploy với `sudo` vì bootstrap không cấp quyền
Docker/root cho toàn bộ user. Với Session Manager, chạy `sudo -i` trước khi vào
`/opt/homate` để có quyền đọc thư mục checkout và secret. Dùng hostname ECR từ output, ví dụ:

```bash
aws ecr get-login-password --region ap-southeast-2 | sudo docker login --username AWS --password-stdin YOUR_REGISTRY_HOST
cd /opt/homate
sudo python3 tools/cloud.py check
sudo python3 tools/cloud.py pull
sudo python3 tools/cloud.py start
sudo python3 tools/cloud.py seed-demo
```

Role EC2 lấy credential tạm qua IMDSv2, không cần AWS access key trên máy chủ.
Ghi DNS A cho domain/subdomain trỏ đến `public_ip` output, rồi:

```bash
sudo python3 tools/cloud.py open
sudo python3 tools/cloud.py renew-cert --dry-run
```

Cài timer gia hạn theo [hướng dẫn cloud](../../docs/cloud-deployment.md#gia-hạn-chứng-chỉ).
Bootstrap chưa cài timer vì checkout và certificate chưa tồn tại. Chỉ seed lần
đầu; kiểm thử giao diện 3D, MQTT, RAG và voice sau khi HTTPS sẵn sàng.

## Dữ liệu, cập nhật và dọn hạ tầng

- Stop/start EC2 giữ EBS, EIP, checkout và volume Compose. Compute dừng tính phí
  khi stopped, nhưng EBS, EIP và registry vẫn có thể phát sinh phí.
- Data volume thuộc một AZ. Không đổi region/AZ của hub đã có dữ liệu chỉ bằng
  sửa tfvars; cần snapshot/migration và kế hoạch thay volume.
- AMI mới của Canonical không tự thay hub đang chạy. Muốn thay máy, xem plan
  với `-replace=aws_instance.hub` trong thời gian bảo trì. Thay user data cũng
  có thể thay EC2. Snapshot EBS và backup DB/key trước thao tác này; volume còn
  không đồng nghĩa backup đã nhất quán hoặc Docker mới tương thích mọi phiên bản.
- Tăng `data_volume_gb` sẽ tăng EBS; chạy `sudo /usr/local/sbin/homate-mount-data`
  để mở rộng ext4 sau khi AWS hoàn tất resize, hoặc khởi động lại máy. Không
  hỗ trợ giảm dung lượng.
- `prevent_destroy` chặn xóa/thay volume dữ liệu, kể cả `terraform destroy`.
  Sau khi chủ động backup và quyết định xóa dữ liệu, chỉnh guard trong
  `compute.tf`, xem lại destroy plan rồi mới áp dụng. ECR không force-delete:
  repository có image cần được dọn chủ động trước khi xóa.
- Bảo vệ state, `.env.production` và key TTS khi backup. Không chạy `down -v`
  để cập nhật ứng dụng. Module chưa có snapshot/backup tự động.

Tham khảo: [Ubuntu AMI chính thức](https://ubuntu.com/aws/docs/aws-how-to/instances/find-ubuntu-images/),
[volume attachment](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/volume_attachment),
[Docker/containerd storage](https://docs.docker.com/engine/daemon),
[cài Docker trên Ubuntu](https://docs.docker.com/engine/install/ubuntu/).
