import aiohttp
import asyncio
import os
import math
from tqdm import tqdm
import json
import ssl
import certifi

class ChunkDownloader:
    def __init__(self, url, file_name, chunk_size=5*1024*1024, max_workers=8, verify_ssl=True, progress_callback=None):
        self.url = url
        self.file_name = file_name
        self.chunk_size = chunk_size
        self.max_workers = max_workers
        self.temp_dir = os.path.join(os.path.dirname(file_name), "temp")
        self.progress_file = os.path.join(
            self.temp_dir, 
            os.path.basename(file_name) + ".progress"
        )
        self.total_size = 0
        self.chunks = []
        self.progress_callback = progress_callback
        self.downloaded_size = 0
        
        # 初始化日志器
        from logger import Logger
        self.logger = Logger.get_logger()
        
        # SSL 配置
        if verify_ssl:
            self.ssl_context = ssl.create_default_context(cafile=certifi.where())
        else:
            self.ssl_context = ssl.create_default_context()
            self.ssl_context.check_hostname = False
            self.ssl_context.verify_mode = ssl.CERT_NONE
        
        self.logger.debug(f"初始化下载器 - URL: {url}, 文件: {file_name}")

    async def get_file_info(self):
        """获取文件大小和真实文件名"""
        self.logger.debug("获取文件信息...")
        async with aiohttp.ClientSession() as session:
            async with session.head(self.url, ssl=self.ssl_context, allow_redirects=True) as response:
                if response.status == 200:
                    size = int(response.headers.get('content-length', 0))
                    
                    # 尝试从Content-Disposition获取文件名
                    filename = None
                    content_disposition = response.headers.get('content-disposition')
                    if content_disposition:
                        import re
                        # 匹配 filename= 或 filename*= 后的文件名
                        matches = re.findall(r"filename\*?=(?:UTF-8'')?([^;]*)", content_disposition)
                        if matches:
                            from urllib.parse import unquote
                            filename = unquote(matches[0].strip('"'))
                            self.logger.debug(f"从Content-Disposition获取到文件名: {filename}")
                    
                    # 如果没有Content-Disposition，尝试从URL获取
                    if not filename:
                        from urllib.parse import urlparse, unquote
                        path = urlparse(str(response.url)).path
                        if path and '/' in path:
                            filename = unquote(path.split('/')[-1])
                            self.logger.debug(f"从URL获取到文件名: {filename}")
                    
                    self.logger.info(f"文件大小: {size} bytes")
                    return size, filename
                raise Exception(f"无法获取文件信息，状态码: {response.status}")

    async def init_download(self):
        # 创建临时目录
        os.makedirs(self.temp_dir, exist_ok=True)
        
        # 获取文件信息
        self.total_size, real_filename = await self.get_file_info()
        
        # 如果获取到真实文件名，更新文件名
        if real_filename and real_filename != os.path.basename(self.file_name):
            new_file_name = os.path.join(os.path.dirname(self.file_name), real_filename)
            self.logger.info(f"使用服务器返回的文件名: {real_filename}")
            self.file_name = new_file_name
            # 更新进度文件路径
            self.progress_file = os.path.join(
                self.temp_dir, 
                os.path.basename(self.file_name) + ".progress"
            )
        
        # 计算分片数量
        chunk_count = math.ceil(self.total_size / self.chunk_size)
        
        # 加载断点续传信息
        if os.path.exists(self.progress_file):
            with open(self.progress_file, 'r') as f:
                self.chunks = json.load(f)
        else:
            # 初始化分片信息
            self.chunks = []
            for i in range(chunk_count):
                start = i * self.chunk_size
                end = min(start + self.chunk_size - 1, self.total_size - 1)
                self.chunks.append({
                    'chunk_id': i,
                    'start': start,
                    'end': end,
                    'completed': False
                })
            self._save_progress()
        
        return real_filename

    def _save_progress(self):
        with open(self.progress_file, 'w') as f:
            json.dump(self.chunks, f)

    async def download_chunk(self, chunk):
        if chunk['completed']:
            if self.progress_callback:
                self.downloaded_size += (chunk['end'] - chunk['start'] + 1)
                self.progress_callback(self.downloaded_size, self.total_size)
            return
        
        chunk_id = chunk['chunk_id']
        self.logger.debug(f"开始下载分片 {chunk_id}")
        headers = {'Range': f'bytes={chunk["start"]}-{chunk["end"]}'}
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.url, headers=headers, ssl=self.ssl_context) as resp:
                    if resp.status == 206:  # 断点续传成功
                        chunk_file = os.path.join(
                            self.temp_dir,
                            f"{os.path.basename(self.file_name)}.part{chunk['chunk_id']}"
                        )
                        chunk_size = 0
                        with open(chunk_file, "wb") as f:
                            async for data in resp.content.iter_chunked(8192):
                                f.write(data)
                                chunk_size += len(data)
                                if self.progress_callback:
                                    self.downloaded_size += len(data)
                                    self.progress_callback(self.downloaded_size, self.total_size)
                        chunk['completed'] = True
                        self._save_progress()
                        self.logger.debug(f"分片 {chunk_id} 下载完成")
                    else:
                        raise Exception(f"下载分片失败，状态码: {resp.status}")
        except Exception as e:
            self.logger.error(f"下载分片 {chunk_id} 出错: {str(e)}")
            raise

    async def merge_files(self):
        self.logger.info("开始合并文件...")
        try:
            with open(self.file_name, 'wb') as outfile:
                for chunk in self.chunks:
                    chunk_file = os.path.join(
                        self.temp_dir,
                        f"{os.path.basename(self.file_name)}.part{chunk['chunk_id']}"
                    )
                    with open(chunk_file, 'rb') as infile:
                        outfile.write(infile.read())
                    os.remove(chunk_file)  # 删除分片文件
            os.remove(self.progress_file)  # 删除进度文件
            self.logger.info("文件合并完成")
        except Exception as e:
            self.logger.error(f"合并文件失败: {str(e)}")
            raise

    async def download(self):
        try:
            self.logger.info("开始下载任务...")
            await self.init_download()
            
            # 获取未完成的分片
            incomplete_chunks = [chunk for chunk in self.chunks if not chunk['completed']]
            self.logger.info(f"共有 {len(incomplete_chunks)} 个分片需要下载")
            
            # 使用信号量限制并发数
            semaphore = asyncio.Semaphore(self.max_workers)
            
            async def download_with_semaphore(chunk):
                async with semaphore:
                    await self.download_chunk(chunk)
            
            # 创建下载任务
            tasks = [download_with_semaphore(chunk) for chunk in incomplete_chunks]
            
            # 等待所有分片下载完成
            await asyncio.gather(*tasks)
            
            # 合并文件
            await self.merge_files()
            
            # 清理临时目录
            if len(os.listdir(self.temp_dir)) == 0:
                os.rmdir(self.temp_dir)
                self.logger.info("清理临时文件完成")
            
            self.logger.info("下载任务完成")
            
        except Exception as e:
            self.logger.error(f"下载任务失败: {str(e)}")
            raise

async def main():
    # 使用另一个测试文件
    url = "https://dl.google.com/chrome/mac/universal/stable/GGRO/googlechrome.dmg"
    file_name = "chrome.dmg"
    
    # 创建下载器实例，可以选择是否验证SSL
    downloader = ChunkDownloader(url, file_name, verify_ssl=True)
    try:
        await downloader.download()
        print(f"下载完成：{file_name}")
    except Exception as e:
        print(f"下载出错：{str(e)}")

if __name__ == "__main__":
    asyncio.run(main())